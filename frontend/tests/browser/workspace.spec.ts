import { test, expect } from "@playwright/test";

test("document style filters show the correct previews", async ({ page }) => {
  await page.goto("/");
  const previews = page.getByRole("button", { name: /^Preview / });
  await expect(previews).toHaveCount(4);
  await page.getByRole("button", { name: "Learning", exact: true }).click();
  await expect(previews).toHaveCount(2);
  await expect(page.getByRole("button", { name: "Preview Study notes" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Preview Educational guide" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Learning", exact: true })).toHaveAttribute("aria-pressed", "true");
  await page.getByRole("button", { name: "Work", exact: true }).click();
  await expect(previews).toHaveCount(2);
  await expect(page.getByRole("button", { name: "Preview Technical documentation" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Preview Professional report" })).toBeVisible();
  await page.getByRole("button", { name: /All styles/ }).click();
  await expect(previews).toHaveCount(4);
});

test("all document previews open with their own content and close", async ({ page }) => {
  await page.goto("/");
  for (const [name, title] of [
    ["Study notes", "The science of remembering."],
    ["Technical documentation", "Built to be understood."],
    ["Professional report", "A wider perspective."],
    ["Educational guide", "One idea. A new beginning."],
  ]) {
    const trigger = page.getByRole("button", { name: `Preview ${name}`, exact: true });
    await trigger.click();
    const dialog = page.getByRole("dialog", { name, exact: true });
    await expect(dialog).toBeVisible();
    await expect(dialog.getByRole("heading", { name: title, exact: true })).toBeVisible();
    await expect(dialog.getByText(/This is a static design sample/)).toBeVisible();
    await dialog.getByRole("button", { name: "Back to workspace" }).click();
    await expect(dialog).not.toBeVisible();
    await expect(trigger).toBeFocused();
  }
});

test("preview supports keyboard opening, focus containment and Escape", async ({ page }) => {
  await page.goto("/");
  const trigger = page.getByRole("button", { name: "Preview Study notes", exact: true });
  await trigger.focus();
  await page.keyboard.press("Enter");
  const dialog = page.getByRole("dialog", { name: "Study notes", exact: true });
  await expect(dialog.getByRole("button", { name: "Close preview" })).toBeFocused();
  await page.keyboard.press("Shift+Tab");
  await expect(dialog.getByRole("button", { name: "Back to workspace" })).toBeFocused();
  await page.keyboard.press("Tab");
  await expect(dialog.getByRole("button", { name: "Close preview" })).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(dialog).not.toBeVisible();
  await expect(trigger).toBeFocused();
});

test("navigation and manual service refresh still work", async ({ page }) => {
  await page.goto("/");
  await expect(page.locator(".service-state")).toHaveText(["Connected", "Connected", "Connected"]);
  await page.getByRole("link", { name: "System status", exact: true }).click();
  await expect(page).toHaveURL(/#system-status$/);
  await page.getByRole("button", { name: "Refresh status", exact: true }).click();
  await expect(page.getByRole("button", { name: "Refresh status", exact: true })).toBeEnabled();
  await expect(page.locator(".service-state")).toHaveText(["Connected", "Connected", "Connected"]);
});

test("service failures show a helpful message without breaking the workspace", async ({ page }) => {
  await page.route("**/api/status", (route) => route.fulfill({
    status: 503,
    contentType: "application/json",
    body: JSON.stringify({ status: "unavailable", checks: { backend: "unavailable", postgres: "unknown", redis: "unknown" } }),
  }));
  await page.goto("/");
  await expect(page.getByText("The API is unreachable. Start the backend and refresh the status.")).toBeVisible();
  await expect(page.locator(".service-state")).toHaveText(["Unavailable", "Not checked", "Not checked"]);
  await page.getByRole("button", { name: "Preview Study notes", exact: true }).click();
  await expect(page.getByRole("dialog", { name: "Study notes", exact: true })).toBeVisible();
});

for (const width of [360, 390, 768, 1024, 1440]) {
  test(`workspace and preview fit a ${width}px viewport`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await page.goto("/");
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await page.getByRole("button", { name: "Preview Study notes", exact: true }).click();
    const dialog = page.getByRole("dialog", { name: "Study notes", exact: true });
    await expect(dialog).toBeVisible();
    expect(await dialog.evaluate((node) => node.scrollWidth <= node.clientWidth)).toBe(true);
    await page.keyboard.press("Escape");
    await expect(dialog).not.toBeVisible();
  });
}
