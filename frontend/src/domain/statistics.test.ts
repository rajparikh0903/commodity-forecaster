import { expect, test } from "vitest";
import { SAVED_HISTORY } from "../data/savedHistory.ts";
import { buildDataset, type ForecastRecord } from "./dataset.ts";
import { cents } from "./format.ts";
import { advantage, averageMisses, directionCalls, ensembleScored, monthlyMisses, rollingError, t95 } from "./statistics.ts";

const saved = buildDataset(SAVED_HISTORY);
const made = (count: number, change: (index: number) => Partial<ForecastRecord> = () => ({})) =>
  buildDataset(SAVED_HISTORY.slice(0, count).map((record, index) => ({ ...record, ...change(index) })));
const nothingSettled = made(5, () => ({ actual: null }));

test("L7 average miss", () => {
  const misses = averageMisses(saved.settled);
  expect(misses).toMatchObject({ count: 78, lgbmCloser: 50 });
  expect(cents(misses?.lgbm ?? 0)).toBe(86.96);
  expect(cents(misses?.naive ?? 0)).toBe(101.75);
  expect(saved.averageMiss).toBeCloseTo(86.9565, 3);
});

test("L7 no settled forecasts gives no average", () => {
  expect(averageMisses(nothingSettled.settled)).toBeNull();
  expect(nothingSettled.averageMiss).toBeNull();
});

test("L8 monthly results, by the month the forecast was made", () => {
  expect(monthlyMisses(saved.settled).map(({ month, lgbm, naive }) => [month.slice(0, 7), cents(lgbm), cents(naive)])).toEqual([
    ["2026-09", 99.05, 83.04], ["2026-10", 62.05, 69.22], ["2026-11", 138.43, 176.31], ["2026-12", 37.93, 76.24]]);
});

test("L8 a month with no results is left out", () => {
  const data = made(83, index => (SAVED_HISTORY[index]?.madeOn.startsWith("2026-10") ? { actual: null } : {}));
  expect(monthlyMisses(data.settled).map(result => result.month.slice(5, 7))).toEqual(["09", "11", "12"]);
  expect(monthlyMisses([])).toEqual([]);
});

test("L9 advantage with its interval", () => {
  const lead = advantage(saved.settled);
  expect(cents(lead?.average ?? 0)).toBe(14.79);
  expect(lead?.interval?.low).toBeCloseTo(-15.7, 1);
  expect(lead?.interval?.high).toBeCloseTo(45.3, 1);
});

test("L9 fewer than 30 results give no interval, 30 do", () => {
  expect(advantage(saved.settled.slice(0, 29))?.interval).toBeNull();
  expect(advantage(saved.settled.slice(0, 30))?.interval).not.toBeNull();
  expect(advantage([])).toBeNull();
});

test("L9 leads that swing back and forth never give NaN", () => {
  const data = made(60, index => ({ naive: 100, actual: 100 + (index % 2 ? 1 : 3), lgbm: 100 + (index % 2 ? 3 : 1), ensemble: null }));
  const interval = advantage(data.settled)?.interval;
  expect(Number.isFinite(interval?.low)).toBe(true);
  expect(interval?.low).toBeLessThanOrEqual(interval?.high ?? NaN);
});

test("t95 agrees with the printed table", () => {
  expect(t95(29)).toBeCloseTo(2.0452, 4);
  expect(t95(77)).toBeCloseTo(1.9913, 4);
  expect(t95(1000)).toBeCloseTo(1.9623, 4);
});

test("L10 direction, beside always making the better constant call", () => {
  expect(directionCalls(saved.settled)).toEqual({ count: 78, right: 55, constant: { call: "down", right: 57 } });
});

test("L10 a price that did not move is left out", () => {
  const data = made(10, index => (index === 0 ? { actual: SAVED_HISTORY[0]?.naive } : {}));
  expect(directionCalls(data.settled).count).toBe(9);
  expect(directionCalls([])).toEqual({ count: 0, right: 0, constant: null });
});

test("L11 rolling error over the last 20 results", () => {
  const points = rollingError(saved), last = points.at(-1);
  expect(points).toHaveLength(78 - 19);
  expect(cents(last?.lgbm ?? 0)).toBe(1.3);
  expect(cents(last?.naive ?? 0)).toBe(2.41);
});

test("L11 no line below 20 results, one point at 20", () => {
  expect(rollingError(made(19))).toEqual([]);
  expect(rollingError(made(20))).toHaveLength(1);
});

test("the ensemble's trial counts only its own settled forecasts", () => {
  expect(ensembleScored(saved.settled)).toBe(0);
  expect(ensembleScored(made(10, index => ({ ensemble: index < 4 ? 4000 : null })).settled)).toBe(4);
});
