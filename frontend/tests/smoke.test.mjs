import test from "node:test";
import assert from "node:assert/strict";

const base = process.env.FRONTEND_TEST_URL ?? "http://127.0.0.1:3000";

test("frontend health is live and uncached", async () => {
  const response = await fetch(`${base}/api/health`);
  assert.equal(response.status, 200);
  assert.equal(response.headers.get("cache-control"), "no-store");
  assert.deepEqual(await response.json(), { status: "ok", service: "documind-frontend" });
});

test("dashboard renders navigation, status and honest phase boundaries", async () => {
  const response = await fetch(base);
  assert.equal(response.status, 200);
  const html = await response.text();
  for (const content of ["DocuMind", "Skip to content", "System status", "Built in chapters", "Phase 1", "Phase 2", "Foundation release", "Find your starting point", "Sample previews", "Design samples only."]) {
    assert.ok(html.includes(content), `Missing ${content}`);
  }
  assert.ok(!html.includes('type="file"'), "Phase 1 must not offer ingestion");
});

test("status proxy reports real dependency health", async () => {
  const response = await fetch(`${base}/api/status`);
  const data = await response.json();
  assert.equal(response.headers.get("cache-control"), "no-store");
  if (process.env.EXPECT_BACKEND_UNAVAILABLE === "1") {
    assert.equal(response.status, 503);
    assert.deepEqual(data.checks, { backend: "unavailable", postgres: "unknown", redis: "unknown" });
  } else {
    assert.equal(response.status, 200);
    assert.equal(data.status, "ok");
    assert.deepEqual(data.checks, { backend: "ok", postgres: "ok", redis: "ok" });
  }
});
