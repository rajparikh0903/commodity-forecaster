// A pretend API and a fixed clock. Everything invented here is TEST DATA and is never shown to a visitor.
import { test as base, expect, type Page, type Route } from "@playwright/test";
import { SAVED_HISTORY } from "../src/data/savedHistory.ts";

export const API = "https://commodity-forecaster-api.onrender.com";
const HEADERS = { "access-control-allow-origin": "*" };

export type Answer = (route: Route) => Promise<void> | void;
export const json = (body: unknown, status = 200): Answer => route => route.fulfill({ status, headers: HEADERS, json: body });
export const text = (body: string, status = 200): Answer => route => route.fulfill({ status, headers: HEADERS, contentType: "text/html", body });
export const offline: Answer = route => route.abort("internetdisconnected");
export const silence: Answer = () => undefined;

type Record = (typeof SAVED_HISTORY)[number];
/** The saved forecasts, in the shape and order the API sends them. */
export const historyRows = (records: Record[] = SAVED_HISTORY) => [...records].reverse().flatMap(day =>
  (["ensemble", "lgbm", "naive"] as const).flatMap(model => (day[model] === null ? [] : [{
    made_on: day.madeOn, model, base_price: day.naive, pred_price: day[model], actual_price: day.actual, abs_error: day.actual === null ? null : Math.abs(day[model] - day.actual)
  }])));

export const newestForecast = (range: unknown = { model: "ensemble", level: 0.8, low: 3478.2, high: 3665.4 }, made_on = "2026-12-29") => ({ commodity: "gold", made_on, horizon_trading_days: 5, base_price: 3564.2, predictions: {}, range });

// TEST DATA: invented checks, one for each possible result.
export const check = (checked_on: string, lgbm_mape: number | null, naive_mape: number | null, error_alarm: boolean | null, drift_share: number | null, drift_alarm: boolean | null) =>
  ({ checked_on, lgbm_mape, naive_mape, error_alarm, drift_share, drift_alarm });
export const MONITORING = {
  checks: [
    check("2026-12-25", 1.8, 2.6, false, 0.2222, false), check("2026-12-28", 2.4, 2.1, true, 0.3333, false),
    check("2026-12-29", 3.4, 2.9, true, 0.6667, true), check("2026-12-30", 1.3, 2.41, false, 0.5556, true)
  ],
  last_retrain: "2026-12-18",
  range: { scored: 8, inside: 7 }
};

// TEST DATA: one answer of the assistant.
export const assistantAnswer = (change: object = {}) => ({
  status: "answered", source: "fixed", opening: null, note: null, data_until: "2026-12-29",
  answer: "LightGBM is ahead, but it could be luck. LightGBM's average miss of $86.96 compares with $101.75 for assuming no change.",
  evidence: [{ title: "Track record, 1 September 2026 to 21 December 2026", link: "/track-record", facts: [{ label: "LightGBM average miss", value: "$86.96" }, { label: "No change average miss", value: "$101.75" }] }],
  ...change
});
const PREFLIGHT = { ...HEADERS, "access-control-allow-headers": "content-type", "access-control-allow-methods": "POST" };

export interface PretendApi { history: Answer; forecast: Answer; monitoring: Answer; "assistant/status": Answer; "assistant/ask": Answer }
export const NOW = new Date("2026-12-30T15:00:00Z");

export async function pretend(page: Page, answers: Partial<PretendApi> = {}) {
  const api: PretendApi = { history: json(historyRows()), forecast: json(newestForecast()), monitoring: json(MONITORING),
    "assistant/status": json({ enabled: true, ai: false }), "assistant/ask": json(assistantAnswer()), ...answers };
  await page.clock.setFixedTime(NOW);
  // No test depends on the internet, so the fonts fall back to the machine's own.
  await page.route(/fontshare\.com|googleapis\.com|gstatic\.com/, route => route.fulfill({ status: 200, headers: HEADERS, contentType: "text/css", body: "" }));
  await page.route(`${API}/**`, route => {
    const name = new URL(route.request().url()).pathname.slice(1) as keyof PretendApi;
    if (route.request().method() === "OPTIONS") return route.fulfill({ status: 200, headers: PREFLIGHT });
    return api[name](route);
  });
  return api;
}

/** A test that also fails when the browser console reports an error (U6). Expected ones are listed in `allowed`. */
export const test = base.extend<{ allowed: RegExp[] }>({
  allowed: [async ({ page }, use) => {
    const allowed: RegExp[] = [], problems: string[] = [];
    page.on("console", message => { if (message.type() === "error" || message.type() === "warning") problems.push(message.text()); });
    page.on("pageerror", error => problems.push(`crash: ${error.message}`));
    await use(allowed);
    expect(problems.filter(problem => !allowed.some(pattern => pattern.test(problem)))).toEqual([]);
  }, { auto: true }]
});
export const FAILED_REQUEST = /Failed to load resource/;
export const live = (page: Page) => expect(page.locator(".data-state")).toContainText("Live, ");
export { expect };
