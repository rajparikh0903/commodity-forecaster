import { expect, test } from "vitest";
import { SAVED_HISTORY } from "../data/savedHistory.ts";
import { buildDataset } from "./dataset.ts";

const saved = buildDataset(SAVED_HISTORY);

test("the saved copy has 83 forecasts, 78 of them settled and 76 backtests", () => {
  expect([saved.forecasts.length, saved.settled.length, saved.backtests]).toEqual([83, 78, 76]);
});

test("due dates follow the trading calendar", () => {
  expect(saved.forecasts.at(-1)?.due).toBe("2027-01-06");
  expect(saved.forecasts.find(forecast => forecast.madeOn === "2026-12-22")?.due).toBe("2026-12-30");
});

test("a close is read from the forecast made that day, else from the result due that day", () => {
  expect(saved.closes[saved.sessions.indexOf("2026-12-29")]).toBe(3564.2);
  expect(saved.closes[saved.sessions.indexOf("2027-01-06")]).toBeNull();
});

test("a day the calendar calls a holiday still counts when a forecast was made on it", () => {
  const record = { naive: 100, lgbm: 101, ensemble: null, actual: null, range: null };
  expect(buildDataset([{ ...record, madeOn: "2026-11-25" }, { ...record, madeOn: "2026-11-26" }]).sessions.slice(0, 3)).toEqual(["2026-11-25", "2026-11-26", "2026-11-27"]);
});

test("an equal miss is a tie", () => {
  const [only] = buildDataset([{ madeOn: "2026-12-01", naive: 100, lgbm: 110, ensemble: null, actual: 105, range: null }]).forecasts;
  expect(only?.closer).toBe("tie");
});
