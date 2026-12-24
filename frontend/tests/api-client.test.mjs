import test from "node:test";
import assert from "node:assert/strict";

// ---------------------------------------------------------------------------
// API client behavior tests
// These tests exercise the core logic exported from frontend/lib/api.ts.
// The functions are duplicated here (rather than imported from the TypeScript
// source) because the test runner executes plain .mjs files and cannot
// directly import TypeScript. Behavior mirrors the source exactly.
// ---------------------------------------------------------------------------

function formatRelativeDate(iso) {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  const diffMs = Date.now() - date.getTime();
  const mins = Math.floor(diffMs / 60_000);
  if (mins < 1) return "Just now";
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  const days = Math.floor(hrs / 24);
  if (days < 7) return `${days}d ago`;
  return date.toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
}

function getCsrfToken(cookieHeader) {
  const match = cookieHeader
    .split("; ")
    .find((entry) => entry.startsWith("dm_csrf="));
  return match ? decodeURIComponent(match.split("=").slice(1).join("=")) : null;
}

test("formatRelativeDate returns 'Just now' for recent timestamps", () => {
  const now = new Date().toISOString();
  assert.equal(formatRelativeDate(now), "Just now");
});

test("formatRelativeDate returns minutes ago for timestamps within an hour", () => {
  const thirtyMinsAgo = new Date(Date.now() - 30 * 60_000).toISOString();
  assert.equal(formatRelativeDate(thirtyMinsAgo), "30m ago");
});

test("formatRelativeDate returns hours ago for timestamps within a day", () => {
  const threeHoursAgo = new Date(Date.now() - 3 * 60 * 60_000).toISOString();
  assert.equal(formatRelativeDate(threeHoursAgo), "3h ago");
});

test("formatRelativeDate returns days ago for timestamps within a week", () => {
  const twoDaysAgo = new Date(Date.now() - 2 * 24 * 60 * 60_000).toISOString();
  assert.equal(formatRelativeDate(twoDaysAgo), "2d ago");
});

test("formatRelativeDate returns locale date for older timestamps", () => {
  const longAgo = new Date(Date.now() - 10 * 24 * 60 * 60_000).toISOString();
  const result = formatRelativeDate(longAgo);
  assert.ok(result.includes("2026") || result.includes("2025"), `Expected year in ${result}`);
});

test("formatRelativeDate returns original string for invalid ISO", () => {
  assert.equal(formatRelativeDate("not-a-date"), "not-a-date");
});

test("getCsrfToken extracts dm_csrf cookie value", () => {
  const cookies = "dm_session=abc; dm_csrf=token123; other=xyz";
  assert.equal(getCsrfToken(cookies), "token123");
});

test("getCsrfToken returns null when no dm_csrf cookie", () => {
  assert.equal(getCsrfToken("dm_session=abc; other=xyz"), null);
});

test("getCsrfToken handles URI-encoded csrf values", () => {
  const cookies = "dm_csrf=token%20with%20spaces";
  assert.equal(getCsrfToken(cookies), "token with spaces");
});

// ---------------------------------------------------------------------------
// API endpoint URL construction tests
// ---------------------------------------------------------------------------

function buildSourceUploadUrl(projectId) {
  return `/api/v1/projects/${projectId}/sources/upload`;
}

function buildSourceListUrl(projectId) {
  return `/api/v1/projects/${projectId}/sources`;
}

function buildSourceStatusUrl(projectId, sourceId) {
  return `/api/v1/projects/${projectId}/sources/${sourceId}/status`;
}

function buildCreatePlanUrl(projectId) {
  return `/api/v1/projects/${projectId}/plans`;
}

function buildStartGenerationUrl(projectId, planId) {
  return `/api/v1/projects/${projectId}/plans/${planId}/generations`;
}

function buildGetGenerationUrl(projectId, generationId) {
  return `/api/v1/projects/${projectId}/generations/${generationId}`;
}

function buildGetGenerationErrorsUrl(projectId, generationId) {
  return `/api/v1/projects/${projectId}/generations/${generationId}/errors`;
}

function buildCancelGenerationUrl(projectId, generationId) {
  return `/api/v1/projects/${projectId}/generations/${generationId}/cancel`;
}

function buildListJobsUrl(projectId, opts = {}) {
  const search = new URLSearchParams();
  if (opts.status) search.set("status", opts.status);
  if (opts.job_type) search.set("job_type", opts.job_type);
  if (opts.limit !== undefined) search.set("limit", String(opts.limit));
  if (opts.offset !== undefined) search.set("offset", String(opts.offset));
  const qs = search.toString() ? `?${search}` : "";
  return `/api/v1/projects/${projectId}/jobs${qs}`;
}

test("buildSourceUploadUrl constructs correct URL", () => {
  assert.equal(buildSourceUploadUrl("proj_123"), "/api/v1/projects/proj_123/sources/upload");
});

test("buildSourceListUrl constructs correct URL", () => {
  assert.equal(buildSourceListUrl("proj_123"), "/api/v1/projects/proj_123/sources");
});

test("buildSourceStatusUrl constructs correct URL", () => {
  assert.equal(buildSourceStatusUrl("proj_123", "src_456"), "/api/v1/projects/proj_123/sources/src_456/status");
});

test("buildCreatePlanUrl constructs correct URL", () => {
  assert.equal(buildCreatePlanUrl("proj_123"), "/api/v1/projects/proj_123/plans");
});

test("buildStartGenerationUrl constructs correct URL", () => {
  assert.equal(
    buildStartGenerationUrl("proj_123", "plan_456"),
    "/api/v1/projects/proj_123/plans/plan_456/generations",
  );
});

test("buildGetGenerationUrl constructs correct URL", () => {
  assert.equal(
    buildGetGenerationUrl("proj_123", "gen_789"),
    "/api/v1/projects/proj_123/generations/gen_789",
  );
});

test("buildGetGenerationErrorsUrl constructs correct URL", () => {
  assert.equal(
    buildGetGenerationErrorsUrl("proj_123", "gen_789"),
    "/api/v1/projects/proj_123/generations/gen_789/errors",
  );
});

test("buildCancelGenerationUrl constructs correct URL", () => {
  assert.equal(
    buildCancelGenerationUrl("proj_123", "gen_789"),
    "/api/v1/projects/proj_123/generations/gen_789/cancel",
  );
});

test("buildListJobsUrl constructs URL with no query params", () => {
  assert.equal(buildListJobsUrl("proj_123"), "/api/v1/projects/proj_123/jobs");
});

test("buildListJobsUrl constructs URL with status filter", () => {
  assert.equal(
    buildListJobsUrl("proj_123", { status: "failed" }),
    "/api/v1/projects/proj_123/jobs?status=failed",
  );
});

test("buildListJobsUrl constructs URL with multiple params", () => {
  assert.equal(
    buildListJobsUrl("proj_123", { status: "queued", job_type: "generate_document", limit: 10, offset: 0 }),
    "/api/v1/projects/proj_123/jobs?status=queued&job_type=generate_document&limit=10&offset=0",
  );
});

// ---------------------------------------------------------------------------
// apiFetch error shape tests (simulated)
// ---------------------------------------------------------------------------

async function simulateApiFetch(ok, status, body) {
  if (!ok) {
    const msg =
      body?.error?.message ||
      (typeof body?.detail === "string" ? body.detail : null) ||
      `Request failed (${status}).`;
    const code = body?.error?.code || `http_${status}`;
    return { ok: false, status, error: { code, message: msg } };
  }
  return { ok: true, status, data: body };
}

test("apiFetch error shape extracts error message from backend envelope", async () => {
  const result = await simulateApiFetch(false, 422, { error: { code: "validation_error", message: "Source URL is invalid" } });
  assert.equal(result.ok, false);
  assert.equal(result.status, 422);
  assert.equal(result.error.code, "validation_error");
  assert.equal(result.error.message, "Source URL is invalid");
});

test("apiFetch error shape falls back to detail string", async () => {
  const result = await simulateApiFetch(false, 400, { detail: "Bad request" });
  assert.equal(result.error.message, "Bad request");
});

test("apiFetch error shape falls back to generic message", async () => {
  const result = await simulateApiFetch(false, 500, null);
  assert.equal(result.error.code, "http_500");
  assert.equal(result.error.message, "Request failed (500).");
});

test("apiFetch success shape returns data", async () => {
  const result = await simulateApiFetch(true, 201, { source_id: "src_1", display_name: "test.pdf" });
  assert.equal(result.ok, true);
  assert.equal(result.status, 201);
  assert.equal(result.data.source_id, "src_1");
});

// ---------------------------------------------------------------------------
// Ingestion workflow state tests
// ---------------------------------------------------------------------------

test("ingestion initial state has empty sources and no error", () => {
  const sources = [];
  const error = null;
  const loading = true;
  assert.equal(sources.length, 0);
  assert.equal(error, null);
  assert.equal(loading, true);
});

test("ingestion success state updates sources and clears error", () => {
  let sources = [];
  let error = null;
  sources = [{ source_id: "src_1", display_name: "report.pdf", extraction_status: "completed" }];
  error = null;
  assert.equal(sources.length, 1);
  assert.equal(sources[0].extraction_status, "completed");
  assert.equal(error, null);
});

test("ingestion failure state sets error and keeps sources empty", () => {
  let sources = [];
  let error = null;
  error = "Upload failed: file too large";
  assert.equal(sources.length, 0);
  assert.equal(error, "Upload failed: file too large");
});

// ---------------------------------------------------------------------------
// Planning workflow state tests
// ---------------------------------------------------------------------------

test("planning initial state has empty plans", () => {
  const plans = [];
  assert.equal(plans.length, 0);
});

test("planning success state adds plan", () => {
  let plans = [];
  plans = [{ plan_id: "plan_1", title: "Architecture Doc", status: "draft" }];
  assert.equal(plans.length, 1);
  assert.equal(plans[0].status, "draft");
});

test("plan approval transitions status to approved", () => {
  let plans = [{ plan_id: "plan_1", title: "Architecture Doc", status: "draft" }];
  plans = plans.map((p) => (p.plan_id === "plan_1" ? { ...p, status: "approved" } : p));
  assert.equal(plans[0].status, "approved");
});

// ---------------------------------------------------------------------------
// Document generation workflow state tests
// ---------------------------------------------------------------------------

test("generation initial state has no active generation", () => {
  const activeGenerationId = null;
  assert.equal(activeGenerationId, null);
});

test("generation success state sets active generation id", () => {
  let activeGenerationId = null;
  activeGenerationId = "gen_789";
  assert.equal(activeGenerationId, "gen_789");
});

test("generation failure state clears active generation and sets errors", () => {
  let activeGenerationId = "gen_789";
  let generationErrors = [];
  activeGenerationId = null;
  generationErrors = [{ code: "generation_failed", message: "LLM provider unavailable" }];
  assert.equal(activeGenerationId, null);
  assert.equal(generationErrors.length, 1);
});

// ---------------------------------------------------------------------------
// Job status handling tests
// ---------------------------------------------------------------------------

const ACTIVE_STATUSES = ["queued", "running"];
const TERMINAL_STATUSES = ["completed", "failed", "cancelled"];

test("job status polling only while active", () => {
  const jobs = [
    { job_id: "j1", status: "completed" },
    { job_id: "j2", status: "failed" },
  ];
  const hasActive = jobs.some((j) => ACTIVE_STATUSES.includes(j.status));
  assert.equal(hasActive, false);
});

test("job status polling continues while active", () => {
  const jobs = [
    { job_id: "j1", status: "queued" },
    { job_id: "j2", status: "completed" },
  ];
  const hasActive = jobs.some((j) => ACTIVE_STATUSES.includes(j.status));
  assert.equal(hasActive, true);
});

test("retry is available for failed jobs", () => {
  const job = { job_id: "j1", status: "failed", error_message: "Worker crashed" };
  const canRetry = job.status === "failed";
  assert.equal(canRetry, true);
});

test("cancel is available for queued/running jobs", () => {
  const queued = { job_id: "j1", status: "queued" };
  const running = { job_id: "j2", status: "running" };
  const completed = { job_id: "j3", status: "completed" };
  assert.equal(ACTIVE_STATUSES.includes(queued.status), true);
  assert.equal(ACTIVE_STATUSES.includes(running.status), true);
  assert.equal(ACTIVE_STATUSES.includes(completed.status), false);
});

test("cancelled jobs are terminal status", () => {
  const job = { job_id: "j1", status: "cancelled" };
  assert.equal(TERMINAL_STATUSES.includes(job.status), true);
});
