import { describe, expect, test, vi } from "vitest";
import { SAVED_HISTORY } from "../data/savedHistory.ts";
import { buildDataset } from "../domain/dataset.ts";
import { readAnswer } from "./assistant.ts";
import { getJson } from "./client.ts";
import { rangeFromApi, withRange } from "./forecast.ts";
import { checkNotOlder, recordsFromApi } from "./history.ts";
import { monitoringFromApi } from "./monitoring.ts";

const TODAY = "2026-12-30";
const row = (change: Record<string, unknown> = {}) => ({ made_on: "2026-12-21", model: "lgbm", base_price: 100, pred_price: 101, actual_price: null, abs_error: null, ...change });
const days = (rows: unknown) => recordsFromApi(rows, TODAY).map(record => record.madeOn);

describe("history", () => {
  test("L1 rows become one record per day, oldest first", () => {
    const records = recordsFromApi([row({ made_on: "2026-12-22" }), row({ actual_price: 104.004 }), row({ model: "ensemble", pred_price: 99 }), row({ model: "naive", pred_price: 100 })], TODAY);
    expect(records).toEqual([
      { madeOn: "2026-12-21", naive: 100, lgbm: 101, ensemble: 99, actual: 104, range: null },
      { madeOn: "2026-12-22", naive: 100, lgbm: 101, ensemble: null, actual: null, range: null }]);
  });

  test("L1 not a list, or an empty one, is refused with a reason", () => {
    for (const body of [null, "text", 5, { detail: "no" }]) expect(() => recordsFromApi(body, TODAY)).toThrow("something other than a list");
    expect(() => recordsFromApi([], TODAY)).toThrow("The API has no forecasts.");
  });

  test("L2 only the bad row or day is left out", () => {
    const good = row({ made_on: "2026-12-22" });
    for (const bad of [null, {}, [], "x", row({ pred_price: 0 }), row({ pred_price: -4 }), row({ pred_price: "101" }), row({ pred_price: null }), row({ base_price: undefined }), row({ base_price: Infinity }), row({ model: "naive" })]) {
      expect(days([bad, good]), JSON.stringify(bad)).toEqual(["2026-12-22"]);
    }
    expect(recordsFromApi([row({ actual_price: "104" })], TODAY)[0]?.actual).toBeNull();
    expect(recordsFromApi([row({ actual_price: -1 })], TODAY)[0]?.actual).toBeNull();
  });

  test("L3 impossible and future days are left out, and the page never freezes", () => {
    const records = recordsFromApi([row(), ...["2026-02-31", "9999-99-99", "9999-12-31", "2026-12-31", "0001-01-01"].map(made_on => row({ made_on }))], TODAY);
    expect(records.map(record => record.madeOn)).toEqual(["2026-12-21"]);
    expect(buildDataset(records).sessions).toHaveLength(6);
  });

  test("L4 the same day sent twice counts once", () => expect(days([row(), row(), row({ model: "naive" }), row({ model: "naive" })])).toEqual(["2026-12-21"]));

  test("D7 older or shorter live data is refused", () => {
    expect(checkNotOlder(SAVED_HISTORY, SAVED_HISTORY)).toBe(SAVED_HISTORY);
    expect(() => checkNotOlder(SAVED_HISTORY.slice(0, -1), SAVED_HISTORY)).toThrow("older or less complete");
    expect(() => checkNotOlder(SAVED_HISTORY.slice(1), SAVED_HISTORY)).toThrow("older or less complete");
  });
});

describe("price range", () => {
  const body = (range: unknown, made_on = "2026-12-29") => ({ made_on, range });
  test("a usable range is added to its own day", () => {
    const records = withRange(SAVED_HISTORY, rangeFromApi(body({ model: "ensemble", level: 0.8, low: 90, high: 110 })));
    expect(records.at(-1)?.range).toEqual({ low: 90, high: 110, level: 0.8 });
    expect(records.at(-2)?.range).toBeNull();
    expect(SAVED_HISTORY.at(-1)?.range).toBeNull();
  });
  test("D9 and D10 anything else gives no range", () => {
    for (const range of [null, undefined, "x", { low: 110, high: 90, level: 0.8 }, { low: 90, high: 90, level: 0.8 }, { low: 90, high: 110 }, { low: null, high: 110, level: 0.8 }]) expect(rangeFromApi(body(range))).toBeNull();
    expect(rangeFromApi(null)).toBeNull();
    expect(withRange(SAVED_HISTORY, rangeFromApi(body({ low: 90, high: 110, level: 0.8 }, "2026-12-28")))).toBe(SAVED_HISTORY);
  });
});

describe("monitoring", () => {
  const check = { checked_on: "2026-12-22", lgbm_mape: 2.04, naive_mape: 3.13, error_alarm: false, drift_share: 0.67, drift_alarm: true };
  test("reads the checks, oldest first", () => {
    const { checks } = monitoringFromApi({ checks: [check, { ...check, checked_on: "2026-12-21" }], last_retrain: "2026-12-18", range: { scored: 5, inside: 4 } }, TODAY);
    expect(checks.map(item => item.checkedOn)).toEqual(["2026-12-21", "2026-12-22"]);
    expect(checks[1]).toMatchObject({ lgbm: 2.04, naive: 3.13, errorAlarm: false, driftAlarm: true, drift: 67 });
  });
  test("M4 several checks on one day count once", () => {
    const { checks } = monitoringFromApi({ checks: [check, { ...check, lgbm_mape: 5 }] }, TODAY);
    expect(checks.map(item => item.lgbm)).toEqual([5]);
  });
  test("M5 and M6 missing values stay empty", () => {
    const empty = monitoringFromApi({ checks: [{ checked_on: "2026-12-22" }], last_retrain: null }, TODAY);
    expect(empty).toEqual({ checks: [{ checkedOn: "2026-12-22", lgbm: null, naive: null, errorAlarm: null, drift: null, driftAlarm: null }], lastRetrain: null, earlierRetrain: null, range: { scored: 0, inside: 0 } });
    expect(monitoringFromApi({ checks: [], earlier_retrain: "2026-12-10" }, TODAY).earlierRetrain).toBe("2026-12-10");
    expect(monitoringFromApi({ checks: [] }, TODAY).checks).toEqual([]);
  });
  test("impossible values are left out", () => {
    const data = monitoringFromApi({ checks: [{ ...check, checked_on: "2026-02-31" }, null, { ...check, lgbm_mape: "2", drift_share: 7 }], last_retrain: "2027-01-01", range: { scored: 1, inside: 3 } }, TODAY);
    expect(data).toMatchObject({ lastRetrain: null, range: { scored: 0, inside: 0 } });
    expect(data.checks).toHaveLength(1);
    expect(data.checks[0]).toMatchObject({ lgbm: null, drift: null });
  });
  test("a check dated in UTC may be one day ahead of New York", () => expect(monitoringFromApi({ checks: [{ ...check, checked_on: "2026-12-31" }] }, TODAY).checks).toHaveLength(1));
  test("something else is refused", () => { for (const body of [null, [], {}, { checks: 3 }]) expect(() => monitoringFromApi(body, TODAY)).toThrow("something other than monitoring results"); });
});

describe("requests", () => {
  const answer = (response: () => Promise<Response>) => vi.stubGlobal("fetch", response);
  test("D4 an error status is named", async () => {
    answer(async () => new Response("down", { status: 503 }));
    await expect(getJson("/x")).rejects.toMatchObject({ message: "The API answered with error 503.", status: 503 });
  });
  test("D5 an unreachable API", async () => {
    answer(() => Promise.reject(new TypeError("Failed to fetch")));
    await expect(getJson("/x")).rejects.toThrow("could not be reached");
  });
  test("D6 an answer that is not JSON", async () => {
    answer(async () => new Response("<html>"));
    await expect(getJson("/x")).rejects.toThrow("could not be read");
  });
  test("D3 no answer in time", async () => {
    vi.spyOn(AbortSignal, "timeout").mockReturnValue(AbortSignal.abort(new DOMException("late", "TimeoutError")));
    answer(() => Promise.reject(new DOMException("late", "TimeoutError")));
    await expect(getJson("/x")).rejects.toThrow("took too long");
  });
});

const goodAnswer = { status: "answered", source: "fixed", opening: null, note: null, answer: "Text.", data_until: "2026-12-29", evidence: [{ title: "Card", link: "/forecasts", facts: [{ label: "Miss", value: "$1.00" }] }] };

test("an answer from the assistant is read", () => {
  expect(readAnswer(goodAnswer)).toEqual({ status: "answered", source: "fixed", opening: null, note: null, answer: "Text.", dataUntil: "2026-12-29", evidence: goodAnswer.evidence });
});

test.each([null, "text", [], {}, { ...goodAnswer, answer: "" }, { ...goodAnswer, answer: 5 }, { ...goodAnswer, status: "great" }])("an unusable answer is refused: %j", body => {
  expect(() => readAnswer(body)).toThrow("could not be read");
});

test("odd details of an answer are dropped", () => {
  const odd = readAnswer({ ...goodAnswer, source: "other", opening: { lang: "hi" }, note: 5, data_until: "yesterday", evidence: [null, { title: "No link" }, { title: "Out", link: "https://evil.example", facts: [] }, { title: "Odd facts", link: "/monitoring", facts: "none" }] });
  expect(odd).toMatchObject({ source: "fixed", opening: null, note: null, dataUntil: null, evidence: [{ title: "Odd facts", link: "/monitoring", facts: [] }] });
  expect(readAnswer({ ...goodAnswer, evidence: "none" }).evidence).toEqual([]);
});

test("the API says whether a forecast was made live; its date decides only for older data", () => {
  const live = (madeOn: string, source?: string | null) =>
    buildDataset(recordsFromApi([row({ made_on: madeOn, model: "lgbm", source }), row({ made_on: madeOn, model: "naive", source })], TODAY)).forecasts[0]?.isLive;
  expect([live("2026-12-22", "live"), live("2026-12-22", "late"), live("2026-12-22", "backtest"), live("2026-12-17", "live")]).toEqual([true, false, false, true]);
  expect([live("2026-12-22"), live("2026-12-22", null), live("2026-12-17")]).toEqual([true, true, false]);
});
