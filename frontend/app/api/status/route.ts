export const dynamic = "force-dynamic";

export async function GET() {
  try {
    const base = process.env.BACKEND_INTERNAL_URL ?? "http://127.0.0.1:8000";
    const upstream = await fetch(`${base}/api/v1/health/ready`, {
      cache: "no-store",
      signal: AbortSignal.timeout(6000),
    });
    const data: unknown = await upstream.json();
    if (
      !data || typeof data !== "object" || !("status" in data) ||
      !["ok", "degraded"].includes(String(data.status)) || !("checks" in data) ||
      !data.checks || typeof data.checks !== "object" ||
      !("postgres" in data.checks) || !("redis" in data.checks) ||
      !["ok", "unavailable"].includes(String(data.checks.postgres)) ||
      !["ok", "unavailable"].includes(String(data.checks.redis))
    ) throw new Error("Invalid backend health response");
    return Response.json({
      status: data.status,
      checks: { backend: "ok", postgres: data.checks.postgres, redis: data.checks.redis },
    }, { status: upstream.ok ? 200 : 503, headers: { "Cache-Control": "no-store" } });
  } catch {
    return Response.json({
      status: "unavailable",
      checks: { backend: "unavailable", postgres: "unknown", redis: "unknown" },
    }, { status: 503, headers: { "Cache-Control": "no-store" } });
  }
}
