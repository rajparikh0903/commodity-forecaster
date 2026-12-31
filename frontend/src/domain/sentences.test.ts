import { describe, expect, test } from "vitest";
import { SAVED_HISTORY } from "../data/savedHistory.ts";
import { buildDataset, type ForecastRecord } from "./dataset.ts";
import { fullDate, shortDate } from "./format.ts";
import type { Check } from "./monitoring.ts";
import * as say from "./sentences.ts";
import { advantage, averageMisses } from "./statistics.ts";

const saved = buildDataset(SAVED_HISTORY);
const one = (change: Partial<ForecastRecord>) => {
  const [forecast] = buildDataset([{ madeOn: "2026-12-01", naive: 100, lgbm: 110, ensemble: null, actual: null, range: null, ...change }]).forecasts;
  if (!forecast) throw new Error("no forecast");
  return forecast;
};
const status = (due: string) => say.openStatus({ due }, "2026-12-30");

test("L6 open results", () => {
  expect(status("2026-12-30")).toBe("Due today");
  expect(status("2026-12-31")).toBe("Due in 1 session");
  expect(status("2027-01-04")).toBe("Due in 2 sessions");
});

test("L6 late results", () => {
  expect(status("2026-12-29")).toBe("Result due soon");
  expect(status("2026-12-28")).toBe("Result overdue");
});

test("L12 settled forecasts", () => {
  expect(say.verdict(one({ actual: 104 }), null)).toBe("Gold closed at $104.00. LightGBM was $6.00 too high. Assuming no change was closer, at $4.00 too low.");
  expect(say.verdict(one({ actual: 112 }), null)).toBe("Gold closed at $112.00. LightGBM was $2.00 too low. Assuming no change was further away, at $12.00 too low.");
  expect(say.verdict(one({ actual: 110 }), null)).toContain("LightGBM was exactly right.");
  expect(say.verdict(one({ actual: 100 }), null)).toContain("Assuming no change was closer, at exactly right.");
  expect(say.verdict(one({ actual: 105 }), null)).toContain("off by the same amount");
});

test("L12 open forecasts", () => {
  expect(say.verdict(one({}), null)).toBe("LightGBM expects gold to rise by $10.00, or 10.0%.");
  expect(say.verdict(one({ lgbm: 90 }), 12)).toBe("LightGBM expects gold to fall by $10.00, or 10.0%. Its average miss is $12.00, so this move is smaller than its usual error.");
  expect(say.verdict(one({ lgbm: 100 }), null)).toBe("LightGBM expects no change.");
});

test("where a forecast came from", () => {
  expect(say.origin(one({ actual: 104 }), shortDate)).toBe("Backtest, filled in later as if made on 1 Dec, from a close of $100.00. Settled.");
  expect(say.origin(one({ madeOn: "2026-12-22" }), shortDate)).toContain("Made live on 22 Dec");
});

test("track record heading follows the data", () => {
  const heading = (average: number, low: number, high: number) => say.trackHeading({ average, count: 80, interval: { low, high } });
  expect(say.trackHeading(advantage(saved.settled))).toBe("LightGBM is ahead, but it could be luck");
  expect(heading(-5, -20, 10)).toBe("LightGBM is behind, but it could be luck");
  expect(heading(5, 1, 9)).toBe("LightGBM is ahead of no change");
  expect(heading(-5, -9, -1)).toBe("LightGBM is behind no change");
  expect(heading(0, -1, 1)).toBe("LightGBM and no change are level");
  expect(say.trackHeading({ average: 3, count: 2, interval: null })).toBe("Too early to tell, with only 2 results");
  expect(say.trackHeading({ average: 3, count: 1, interval: null })).toBe("Too early to tell, with only 1 result");
  expect(say.trackHeading(null)).toBe("No forecast has a result yet");
});

test("track record says when there are too few results", () => {
  const live = saved.settled.filter(forecast => forecast.isLive), misses = averageMisses(live), lead = advantage(live);
  if (!misses || !lead) throw new Error("no results");
  expect(say.trackVerdict(misses, lead)).toContain("over 2 settled forecasts. That is too few to judge");
});

test("direction", () => {
  expect(say.directionSentence({ count: 78, right: 55, constant: { call: "down", right: 57 } })).toBe('LightGBM called up or down correctly in 55 of 78 forecasts, 2 fewer than always saying "down" would have.');
  expect(say.directionSentence({ count: 5, right: 3, constant: { call: "up", right: 3 } })).toContain("exactly as many as");
  expect(say.directionSentence({ count: 0, right: 0, constant: null })).toBe("No settled forecast with a price move yet.");
});

describe("monitoring", () => {
  const check = (change: Partial<Check>): Check => ({ checkedOn: "2026-12-22", lgbm: 2, naive: 3, errorAlarm: false, drift: 20, driftAlarm: false, ...change });

  test("M1 a heading for each result", () => {
    expect(say.monitoringHeading(check({}))).toBe("Error and drift are both fine");
    expect(say.monitoringHeading(check({ driftAlarm: true }))).toBe("Error is fine, drift is not");
    expect(say.monitoringHeading(check({ errorAlarm: true }))).toBe("Drift is fine, error is not");
    expect(say.monitoringHeading(check({ errorAlarm: true, driftAlarm: true }))).toBe("Error and drift both raised an alarm");
  });

  test("M1 and M5 a heading when a check has no result", () => {
    expect(say.monitoringHeading(check({ lgbm: null, naive: null }))).toBe("Drift is fine, no error to check yet");
    expect(say.monitoringHeading(check({ lgbm: null, naive: null, driftAlarm: true }))).toBe("Drift raised an alarm");
    expect(say.monitoringHeading(check({ drift: null, driftAlarm: null }))).toBe("Error is fine, drift was not checked");
    expect(say.monitoringHeading(check({ errorAlarm: true, drift: null, driftAlarm: null }))).toBe("Error raised an alarm");
    expect(say.monitoringHeading(check({ lgbm: null, naive: null, errorAlarm: null, drift: null, driftAlarm: null }))).toBe("Nothing was measured on this day");
  });

  test("M2 exactly on a limit", () => {
    expect(say.errorSentence(check({ lgbm: 3, naive: 4 }))).toContain("That is within the 3% limit and no worse");
    expect(say.driftSentence(check({ drift: 50, driftAlarm: true }))).toBe("50% of the checked inputs look different from the year before. An alarm starts at 50%.");
  });

  test("M3 the reason for an error alarm", () => {
    expect(say.errorSentence(check({ lgbm: 2.5, naive: 2.1, errorAlarm: true }))).toContain("under the 3% limit but worse than no change");
    expect(say.errorSentence(check({ lgbm: 3.5, naive: 3.9 }))).toMatch(/above the 3% limit\.$/);
    expect(say.errorSentence(check({ lgbm: 3.5, naive: 3.1 }))).toContain("above the 3% limit and worse than no change");
  });

  test("M5 no error value", () => expect(say.errorSentence(check({ lgbm: null }))).toBe("Nothing scored yet, so there is no error to check."));

  test("retraining and the price range", () => {
    expect(say.retrainSentence(null, 0, fullDate)).toContain("No retrain has been recorded yet");
    expect(say.retrainSentence("2026-12-18", 7, fullDate)).toBe("The last retrain used data up to 18 December 2026. 7 of the 20 waiting days have passed, so an alarm cannot start another yet.");
    expect(say.retrainSentence("2026-11-18", 20, fullDate)).toContain("The 20-day wait is over");
    expect(say.retrainSentence(null, 0, fullDate, "2026-12-10")).toBe("The last retrain used data up to 10 December 2026. The next alarm can start another straight away.");
    expect(say.rangeSentence({ scored: 0, inside: 0 }, 80)).toContain("No price range has a result yet");
    expect(say.rangeSentence({ scored: 8, inside: 7 }, 80)).toContain("7 of 8 cases, or 87.5%. The aim is 80%.");
  });
});
