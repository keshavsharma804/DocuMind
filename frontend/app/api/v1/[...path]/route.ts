import { NextRequest, NextResponse } from "next/server";

const BACKEND_URL = (process.env.BACKEND_INTERNAL_URL || "http://127.0.0.1:8000").replace(/\/$/, "");

const FORWARDED_REQ_HEADERS = [
  "cookie",
  "x-csrf-token",
  "content-type",
  "origin",
  "idempotency-key",
  "accept",
  "authorization",
];

const FORWARDED_RES_HEADERS = [
  "content-type",
  "content-disposition",
  "x-request-id",
  "x-document-version",
  "x-export-id",
  "x-export-sha256",
  "cache-control",
];

async function proxy(request: NextRequest, context: { params: Promise<{ path: string[] }> }) {
  const { path } = await context.params;
  const search = request.nextUrl.search || "";
  const target = `${BACKEND_URL}/api/v1/${path.join("/")}${search}`;

  const reqHeaders = new Headers();
  for (const name of FORWARDED_REQ_HEADERS) {
    const val = request.headers.get(name);
    if (val) reqHeaders.set(name, val);
  }
  // Ensure backend Origin check matches the local browser origin if present
  if (!reqHeaders.has("origin")) {
    const host = request.headers.get("host");
    if (host && (request.method === "POST" || request.method === "PATCH" || request.method === "DELETE")) {
      reqHeaders.set("origin", `${request.nextUrl.protocol}//${host}`);
    }
  }

  try {
    const init: RequestInit = {
      method: request.method,
      headers: reqHeaders,
      cache: "no-store",
      redirect: "manual",
      signal: AbortSignal.timeout(120_000),
    };
    if (request.method !== "GET" && request.method !== "HEAD") {
      const bodyBytes = await request.arrayBuffer();
      if (bodyBytes.byteLength > 0) {
        init.body = bodyBytes;
      }
    }

    const upstream = await fetch(target, init);
    const resHeaders = new Headers();
    for (const name of FORWARDED_RES_HEADERS) {
      const val = upstream.headers.get(name);
      if (val) resHeaders.set(name, val);
    }

    // Preserve every Set-Cookie header so HttpOnly dm_session and dm_csrf work same-origin.
    const setCookies =
      typeof upstream.headers.getSetCookie === "function"
        ? upstream.headers.getSetCookie()
        : [];
    for (const cookie of setCookies) {
      resHeaders.append("set-cookie", cookie);
    }

    if (upstream.status === 204 || upstream.status === 304) {
      return new NextResponse(null, { status: upstream.status, headers: resHeaders });
    }

    const bytes = await upstream.arrayBuffer();
    return new NextResponse(bytes, { status: upstream.status, headers: resHeaders });
  } catch {
    return NextResponse.json(
      {
        error: {
          code: "backend_unavailable",
          message: "The DocuMind API is temporarily unreachable. Confirm the backend service is running.",
        },
      },
      { status: 503 },
    );
  }
}

export const GET = proxy;
export const POST = proxy;
export const PATCH = proxy;
export const PUT = proxy;
export const DELETE = proxy;
