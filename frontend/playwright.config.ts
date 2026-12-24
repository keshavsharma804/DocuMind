import { defineConfig } from "@playwright/test";
import { tmpdir } from "node:os";
import path from "node:path";

export default defineConfig({
  testDir: "./tests/browser",
  fullyParallel: true,
  workers: 2,
  expect: { timeout: 10_000 },
  reporter: "list",
  outputDir: path.join(tmpdir(), "documind-ui-test-results"),
  use: {
    baseURL: process.env.FRONTEND_TEST_URL ?? "http://127.0.0.1:3000",
    browserName: "chromium",
    channel: process.env.PLAYWRIGHT_CHANNEL || undefined,
    viewport: { width: 1440, height: 1000 },
    trace: "retain-on-failure",
  },
});
