import { expect, test } from "@playwright/test";

// Run by hand:  npm run real-api
// It needs the live API to allow requests from http://localhost:4173, or a build made with VITE_API_BASE pointing at an API that does.
test("the live API answers, and the page shows its data", async ({ page }) => {
  await page.goto("/forecasts");
  await expect(page.locator(".data-state")).toContainText("Live, data to", { timeout: 150_000 });
  expect(await page.locator(".entry").count()).toBeGreaterThanOrEqual(83);
});
