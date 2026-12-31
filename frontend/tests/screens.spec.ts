import { SAVED_HISTORY } from "../src/data/savedHistory.ts";
import { check, expect, FAILED_REQUEST, historyRows, json, live, MONITORING, pretend, silence, test } from "./pretend.ts";

const heading = "h1";

test("S2 choosing a forecast with the mouse, the buttons and the keyboard", async ({ page }) => {
  await pretend(page);
  await page.goto("/forecasts");
  await live(page);
  const button = (name: string) => page.getByRole("button", { name, exact: true });
  await expect(button("Later")).toBeDisabled();
  await expect(button("Newest")).toBeDisabled();
  await button("Earlier").click();
  await expect(page.locator(heading)).toHaveText("Gold on Tuesday 5 January 2027");
  await button("Later").click();
  await expect(page.locator(heading)).toHaveText("Gold on Wednesday 6 January 2027");
  await page.locator(".entry").nth(2).click();
  await expect(page.locator(heading)).toHaveText("Gold on Monday 4 January 2027");
  await page.locator(".entry[aria-current]").focus();
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("Enter");
  await expect(page.locator(heading)).toHaveText("Gold on Thursday 31 December 2026");
  await page.keyboard.press("End");
  await page.keyboard.press("Enter");
  await expect(page.locator(heading)).toHaveText("Gold on Wednesday 9 September 2026");
  await expect(button("Earlier")).toBeDisabled();
  await page.keyboard.press("Home");
  await expect(page.locator(".entry").first()).toBeFocused();
  await button("Newest").click();
  await expect(page.locator(heading)).toHaveText("Gold on Wednesday 6 January 2027");
});

test("S3 filters, and a filter that matches nothing", async ({ page }) => {
  const api = await pretend(page);
  await page.goto("/forecasts");
  await live(page);
  for (const [name, count] of [["Open", 5], ["Settled", 78], ["All", 83]] as const) {
    await page.getByRole("group", { name: "Show forecasts" }).getByRole("button", { name }).click();
    await expect(page.locator(".entry")).toHaveCount(count);
  }
  api.history = json(historyRows(SAVED_HISTORY.map(day => ({ ...day, actual: day.actual ?? 3600 }))));
  await page.goto("/forecasts?show=open");
  await expect(page.getByText("No open forecasts. A new one is added after each trading day.")).toBeVisible();
  await page.getByRole("button", { name: "Show all forecasts" }).click();
  await expect(page.locator(".entry")).toHaveCount(83);
});

test("S4 pointing at the chart reads the day, clicking opens its forecast", async ({ page }) => {
  await pretend(page);
  await page.goto("/forecasts?made=2026-12-21");
  await live(page);
  const chart = page.getByRole("img", { name: /Gold closes from/ });
  const box = await chart.boundingBox();
  const dueDate = await page.locator(".chart .end.is-lgbm").boundingBox();
  if (!box || !dueDate) throw new Error("The chart was not drawn.");
  await page.mouse.move(dueDate.x + 6, box.y + 100);
  await expect(page.locator(".readout")).toHaveText("Tue 29 Dec: closed at $3,564.20, LightGBM forecast $3,658.50.");
  await expect(page.locator(".chart .crosshair")).toHaveCount(1);
  const session = await page.locator(".chart .window").evaluate(node => node.getBoundingClientRect().width / 5);
  await page.mouse.click(dueDate.x + 6 - session, box.y + 100);
  await expect(page.locator(heading)).toHaveText("Gold on Monday 28 December 2026");
  await page.mouse.move(5, 5);
  await expect(page.locator(".readout")).toHaveText("Point at a day to read it, or click to open the forecast due that day.");
});

test("S4 a day with no forecast due does nothing", async ({ page }) => {
  await pretend(page);
  await page.goto("/forecasts?made=2026-09-01&range=all");
  await live(page);
  const box = await page.locator(".chart svg").boundingBox();
  if (!box) throw new Error("The chart was not drawn.");
  await page.mouse.click(box.x + 8, box.y + 100);
  await expect(page.locator(".readout")).toHaveText("Tue 1 Sept: closed at $4,396.40, no forecast due.");
  await expect(page.locator(heading)).toHaveText("Gold on Wednesday 9 September 2026");
});

test("S5 a shared link opens the same view, and Back and Forward work", async ({ page }) => {
  await pretend(page);
  await page.goto("/forecasts?made=2026-12-21&show=settled&range=2m");
  await live(page);
  await expect(page.locator(heading)).toHaveText("Gold on Tuesday 29 December 2026");
  await expect(page.locator('[aria-pressed="true"]')).toHaveText(["Settled", "2 months"]);
  await page.locator(".entry").nth(3).click();
  await expect(page.locator(heading)).toHaveText("Gold on Wednesday 23 December 2026");
  await expect(page).toHaveURL(/show=settled&range=2m/);
  await page.goBack();
  await expect(page.locator(heading)).toHaveText("Gold on Tuesday 29 December 2026");
  await page.goForward();
  await expect(page.locator(heading)).toHaveText("Gold on Wednesday 23 December 2026");
});

test("S5 unknown choices fall back, and unknown pages say so", async ({ page }) => {
  await pretend(page);
  await page.goto("/forecasts?made=2020-01-01&show=nope&range=%3Cscript%3E");
  await live(page);
  await expect(page.locator(heading)).toHaveText("Gold on Wednesday 6 January 2027");
  await expect(page.locator('[aria-pressed="true"]')).toHaveText(["All", "1 month"]);
  await page.goto("/monitoring?day=never&show=x");
  await expect(page.locator(".entry[aria-current]")).toContainText("Wed 30 Dec");
  await page.goto("/nothing/here");
  await expect(page.locator(heading)).toHaveText("This page was not found");
  await page.getByRole("link", { name: "Go to the forecasts" }).click();
  await expect(page).toHaveURL(/\/forecasts$/);
  await page.goto("/");
  await expect(page).toHaveURL(/\/forecasts$/);
});

test("S6 track record figures", async ({ page }) => {
  await pretend(page);
  await page.goto("/track-record");
  await live(page);
  await expect(page.locator(heading)).toHaveText("LightGBM is ahead, but it could be luck");
  const main = page.getByRole("main");
  for (const words of [
    "2 live results and 76 backtests.", "LightGBM missed by $86.96 on average and no change by $101.75, over 78 settled forecasts.",
    "LightGBM's average miss is $14.79 smaller than no change's. The 95% interval runs from \u221215.75 to +45.33.", "in 55 of 78 forecasts, 2 fewer than always saying \"down\" would have",
    "0 of 120 scored days."
  ]) await expect(main).toContainText(words);
  const months = page.getByRole("table", { name: "Average miss per month, in US dollars" });
  for (const [name, lgbm, naive] of [["September", "99.05", "83.04"], ["October", "62.05", "69.22"], ["November", "138.43", "176.31"], ["December", "37.93", "76.24"]] as const) {
    await expect(months.getByRole("row", { name: new RegExp(name) }).getByRole("cell").filter({ hasText: /\d/ })).toHaveText([lgbm, naive]);
  }
  await expect(page.getByRole("table", { name: /long-run tests/ }).getByRole("row", { name: /LightGBM 2012 to 2026/ })).toContainText("\u22124.5%");
});

test("S6 Live and Backtests, and a set with no results", async ({ page }) => {
  const api = await pretend(page);
  await page.goto("/track-record");
  await live(page);
  await page.getByRole("button", { name: "Live" }).click();
  await expect(page.locator(heading)).toHaveText("Too early to tell, with only 2 results");
  await expect(page.locator(".verdict")).toContainText("That is too few to judge: it takes at least 30 results");
  await page.getByRole("button", { name: "Backtests" }).click();
  await expect(page.locator(".verdict")).toContainText("over 76 settled forecasts");
  await expect(page).toHaveURL(/show=backtests/);
  api.history = json(historyRows(SAVED_HISTORY.map(day => ({ ...day, actual: null }))));
  await page.goto("/track-record");
  await live(page);
  await expect(page.locator(heading)).toHaveText("No forecast has a result yet");
  await expect(page.getByRole("main")).toContainText("Each result arrives five sessions after its forecast.");
  await expect(page.getByRole("main")).not.toContainText("NaN");
});

test("S7 monitoring: the list, both limits, the rolling error and the last retrain", async ({ page }) => {
  await pretend(page);
  await page.goto("/monitoring");
  await expect(page.locator(".data-state")).toHaveText("Live, checked on 30 Dec");
  await expect(page.locator(heading)).toHaveText("Error is fine, drift is not");
  await expect(page.locator(".entry .note:nth-child(3)")).toHaveText(["Drift alarm", "Both alarms", "Error alarm", "No alarm"]);
  await expect(page.locator(".reference-label")).toHaveText(["Limit 3%", "Limit 50%", "20 days", "Aim 80%"]);
  const main = page.getByRole("main");
  await expect(main).toContainText("The last retrain used data up to 18 December 2026. 6 of the 20 waiting days have passed");
  await expect(main).toContainText("inside the range in 7 of 8 cases, or 87.5%");
  await expect(page.getByRole("img", { name: /At the end LightGBM is at 1.30% and no change at 2.41%/ })).toBeVisible();
  const chart = await page.getByRole("img", { name: /Average error over/ }).boundingBox();
  if (!chart) throw new Error("The chart was not drawn.");
  await page.mouse.move(chart.x + chart.width - 70, chart.y + 80);
  await expect(page.locator(".readout")).toHaveText("Tue 29 Dec: LightGBM 1.30%, no change 2.41%.");
});

test("M1 each result has its own label and heading", async ({ page }) => {
  await pretend(page);
  for (const [day, title, label] of [["2026-12-25", "Error and drift are both fine", "No alarm"], ["2026-12-28", "Drift is fine, error is not", "Error alarm"], ["2026-12-29", "Error and drift both raised an alarm", "Both alarms"], ["2026-12-30", "Error is fine, drift is not", "Drift alarm"]] as const) {
    await page.goto(`/monitoring?day=${day}`);
    await expect(page.locator(heading)).toHaveText(title);
    await expect(page.locator(".sheet-head")).toContainText(label);
  }
  await page.getByRole("button", { name: "Alarms" }).click();
  await expect(page.locator(".entry")).toHaveCount(3);
  await page.getByRole("button", { name: "No alarm" }).click();
  await expect(page.locator(".entry")).toHaveCount(1);
});

test("M2 and M3 exactly on the limits, and an error that only loses to no change", async ({ page }) => {
  await pretend(page, { monitoring: json({ ...MONITORING, checks: [check("2026-12-29", 2.5, 2.1, true, 0.2, false), check("2026-12-30", 3, 3.4, false, 0.5, true)] }) });
  await page.goto("/monitoring");
  await expect(page.locator(heading)).toHaveText("Error is fine, drift is not");
  await expect(page.getByRole("main")).toContainText("That is within the 3% limit and no worse than no change.");
  await expect(page.getByRole("main")).toContainText("An alarm starts at 50%.");
  await page.getByRole("button", { name: "Earlier" }).click();
  await expect(page.getByRole("main")).toContainText("under the 3% limit but worse than no change, which also counts as an alarm.");
});

test("M4 to M6 repeated days, missing values and missing tables", async ({ page }) => {
  const api = await pretend(page, { monitoring: json({ checks: [check("2026-12-29", 5, 1, true, null, null), check("2026-12-29", null, null, false, null, null)], last_retrain: null, range: { scored: 0, inside: 0 } }) });
  await page.goto("/monitoring");
  const main = page.getByRole("main");
  await expect(page.locator(".entry")).toHaveCount(1);
  for (const words of ["Nothing scored yet", "The drift check has no result for this day.", "No retrain has been recorded yet", "No price range has a result yet"]) await expect(main).toContainText(words);
  await expect(main).not.toContainText("NaN");
  api.monitoring = json({ ...MONITORING, last_retrain: null, earlier_retrain: "2026-12-10" });
  await page.reload();
  await expect(main).toContainText("The last retrain used data up to 10 December 2026. The next alarm can start another straight away.");
  await expect(main).not.toContainText("waiting days");
  api.monitoring = json({ checks: [], last_retrain: null, range: { scored: 0, inside: 0 } });
  await page.reload();
  await expect(page.locator(heading)).toHaveText("No checks yet");
  await expect(main).toContainText("The first daily check will appear here after the next daily run.");
  await expect(page.getByRole("img", { name: /Average error over/ })).toBeVisible();
});

test("M7 no /monitoring yet, or a failure: a message, Try again, and the other screens still work", async ({ page, allowed }) => {
  allowed.push(FAILED_REQUEST);
  const api = await pretend(page, { monitoring: json({ detail: "Not Found" }, 404) });
  await page.goto("/monitoring");
  await expect(page.getByRole("alert")).toContainText("The API does not offer monitoring results yet.");
  await page.getByRole("link", { name: "Track record" }).click();
  await expect(page.locator(heading)).toHaveText("LightGBM is ahead, but it could be luck");
  api.monitoring = json({}, 503);
  await page.getByRole("link", { name: "Monitoring" }).click();
  await expect(page.getByRole("alert")).toContainText("The API answered with error 503.");
  api.monitoring = json(MONITORING);
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.locator(heading)).toHaveText("Error is fine, drift is not");
});

test("monitoring shows grey rows while it loads", async ({ page }) => {
  await pretend(page, { monitoring: silence });
  await page.goto("/monitoring");
  await expect(page.locator(heading)).toHaveText("Loading the daily checks");
  await expect(page.locator(".placeholder").last()).toBeVisible();
  await expect(page.locator(".data-state")).toHaveText("Checking for live data");
});

test("monitoring with fewer than 20 results says why there is no line", async ({ page }) => {
  await pretend(page, { history: json(historyRows(SAVED_HISTORY.map((day, index) => (index < 5 ? day : { ...day, actual: null })))) });
  await page.goto("/monitoring");
  await expect(page.getByRole("main")).toContainText("This line needs 20 results. There are 5 results so far.");
});

test("S8 moving between screens, also while loading", async ({ page }) => {
  await pretend(page, { history: silence, forecast: silence, monitoring: silence });
  await page.goto("/forecasts");
  for (const [name, path] of [["Track record", "track-record"], ["Monitoring", "monitoring"], ["Forecasts", "forecasts"]] as const) {
    const link = page.getByRole("navigation").getByRole("link", { name });
    await link.click();
    await expect(page).toHaveURL(new RegExp(`/${path}$`));
    await expect(link).toHaveAttribute("aria-current", "page");
    await expect(link).toBeFocused();
    await expect(page.locator('.screens [aria-current="page"]')).toHaveCount(1);
  }
});

test("S9 a crash shows a message and a reload button, never a blank page", async ({ page, allowed }) => {
  allowed.push(/made-up crash/);
  await pretend(page);
  await page.addInitScript(() => { Object.defineProperty(Intl.DateTimeFormat.prototype, "format", { get: () => { throw new Error("made-up crash"); } }); });
  await page.goto("/forecasts");
  await expect(page.locator(heading)).toHaveText("Something went wrong on this page");
  await expect(page.getByRole("button", { name: "Reload the page" })).toBeVisible();
});

test("on a phone the list opens with 8 rows, and opening one brings the forecast into view", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 800 });
  await pretend(page);
  await page.goto("/forecasts");
  await live(page);
  await expect(page.locator(".entry")).toHaveCount(8);
  await page.getByRole("button", { name: "Show all 83" }).click();
  await expect(page.locator(".entry").nth(8)).toBeFocused();
  await page.locator(".entry").nth(9).click();
  await expect(page.locator("#sheet")).toBeFocused();
  expect(await page.evaluate(() => window.scrollY)).toBe(0);
});
