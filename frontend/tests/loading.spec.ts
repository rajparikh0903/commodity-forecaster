import type { Route } from "@playwright/test";
import { SAVED_HISTORY } from "../src/data/savedHistory.ts";
import { expect, FAILED_REQUEST, historyRows, json, live, newestForecast, offline, pretend, silence, test, text } from "./pretend.ts";

const SAVED = "Live data unavailable, showing a saved copy to 29 Dec";
const state = ".data-state";

test("D1 a correct answer shows Live with the newest date", async ({ page }) => {
  await pretend(page);
  await page.goto("/");
  await expect(page.locator(state)).toHaveText("Live, data to 29 Dec");
  await expect(page.getByRole("button", { name: "Try again" })).toHaveCount(0);
  await expect(page.locator(".scale-note")).toContainText("Ensemble's 80% range, 3,478.20 to 3,665.40.");
});

test("D2 a slow answer shows the saved copy straight away", async ({ page }) => {
  let answer: () => void = () => undefined;
  const wait = new Promise<void>(done => { answer = done; });
  await pretend(page, { history: async route => { await wait; await json(historyRows())(route); } });
  await page.goto("/forecasts");
  await expect(page.locator(state)).toHaveText("Checking for live data");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Gold on Wednesday 6 January 2027");
  answer();
  await live(page);
});

test("D3 no answer: the saved copy, a reason and Try again after 90 seconds", async ({ page }) => {
  await pretend(page, { history: silence, forecast: silence });
  // The browser's own request timer cannot be sped up, so its 90 seconds are replaced by one, and recorded.
  await page.addInitScript(() => {
    const real = AbortSignal.timeout.bind(AbortSignal);
    AbortSignal.timeout = time => { document.documentElement.dataset.limit = String(time); return real(1000); };
  });
  await page.goto("/forecasts");
  await expect(page.locator(state)).toHaveText("Checking for live data");
  await expect(page.locator(state)).toContainText(SAVED);
  await expect(page.locator(state)).toContainText("The API took too long to answer.");
  await expect(page.locator("html")).toHaveAttribute("data-limit", "90000");
  await expect(page.getByRole("button", { name: "Try again" })).toBeVisible();
});

const failures = [
  ["D4 error 500", text("broken", 500), "The API answered with error 500."],
  ["D4 error 503", json({ detail: "asleep" }, 503), "The API answered with error 503."],
  ["D5 offline", offline, "could not be reached"],
  ["D5 the API refuses the page", ((route: Route) => route.fulfill({ status: 200, headers: { "access-control-allow-origin": "https://elsewhere.test" }, json: historyRows() })), "could not be reached"],
  ["D6 not JSON", text("<html>hello"), "could not be read"],
  ["D6 not a list", json({ rows: [] }), "something other than a list"],
  ["D6 an empty list", json([]), "The API has no forecasts."],
  ["D7 older data", json(historyRows(SAVED_HISTORY.slice(0, -2))), "older or less complete"],
  ["D7 fewer forecasts", json(historyRows(SAVED_HISTORY.slice(20))), "older or less complete"]
] as const;
for (const [name, history, reason] of failures) {
  test(`${name}: the saved copy, a reason and Try again`, async ({ page, allowed }) => {
    allowed.push(FAILED_REQUEST, /CORS policy/);
    await pretend(page, { history });
    await page.goto("/forecasts");
    await expect(page.locator(state)).toContainText(SAVED);
    await expect(page.locator(state)).toContainText(reason);
    await expect(page.getByRole("button", { name: "Try again" })).toBeVisible();
    await expect(page.locator(".entry")).toHaveCount(83);
    await expect(page.locator(".is-range")).toHaveCount(0);   // never a mix of saved and live
  });
}

test("D8 Try again changes to Live with no reload", async ({ page, allowed }) => {
  allowed.push(FAILED_REQUEST);
  const api = await pretend(page, { history: json({}, 503) });
  await page.goto("/forecasts?made=2026-12-21");
  await expect(page.locator(state)).toContainText("Live data unavailable");
  await page.evaluate(() => { document.body.dataset.same = "yes"; });
  api.history = json(historyRows());
  await page.getByRole("button", { name: "Try again" }).click();
  await live(page);
  await expect(page.locator("body")).toHaveAttribute("data-same", "yes");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Gold on Tuesday 29 December 2026");
});

const noRange = [
  ["D9 /forecast fails", json({}, 500)], ["D9 no range", json(newestForecast(null))], ["D9 not JSON", text("oops")],
  ["D10 low above high", json(newestForecast({ level: 0.8, low: 3700, high: 3500 }))], ["D10 another day", json(newestForecast(undefined, "2026-12-28"))]
] as const;
for (const [name, forecast] of noRange) {
  test(`${name}: live forecasts without the range`, async ({ page, allowed }) => {
    allowed.push(FAILED_REQUEST);
    const answered = page.waitForResponse(/\/forecast$/);
    await pretend(page, { forecast });
    await page.goto("/forecasts");
    await answered;
    await live(page);
    await expect(page.locator(".is-range")).toHaveCount(0);
    await expect(page.locator(".scale-note")).toContainText("Average LightGBM miss");
  });
}

test("D11 old data says how far behind it is", async ({ page }) => {
  await pretend(page);
  await page.clock.setFixedTime(new Date("2027-01-06T15:00:00Z"));
  await page.goto("/forecasts");
  await expect(page.locator(state)).toHaveText("Live, data to 29 Dec, 4 sessions behind");
  await expect(page.locator(".entry").nth(1)).toContainText("Result due soon");
  await expect(page.locator(".entry").nth(4)).toContainText("Result overdue");
});

test("D12 the open forecast stays open when the answer arrives", async ({ page }) => {
  let answer: () => void = () => undefined;
  const wait = new Promise<void>(done => { answer = done; });
  await pretend(page, { history: async route => { await wait; await json(historyRows())(route); } });
  await page.goto("/forecasts");
  await page.getByRole("link", { name: /Tue 22 Dec/ }).click();
  const heading = page.getByRole("heading", { level: 1 });
  await expect(heading).toHaveText("Gold on Tuesday 22 December 2026");
  answer();
  await live(page);
  await expect(heading).toHaveText("Gold on Tuesday 22 December 2026");
});

test("L3 impossible dates from the API never freeze the page", async ({ page }) => {
  const bad = ["9999-99-99", "9999-12-31", "2026-02-31"].map(made_on => ({ made_on, model: "lgbm", base_price: 4000, pred_price: 4100, actual_price: null, abs_error: null }));
  await pretend(page, { history: json([...bad, ...historyRows()]) });
  await page.goto("/forecasts");
  await expect(page.locator(state)).toHaveText("Live, data to 29 Dec");
  await expect(page.locator(".entry")).toHaveCount(83);
});
