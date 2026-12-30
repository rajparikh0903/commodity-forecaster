import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { expect, test } from "vitest";
import { buildDataset } from "./dataset.ts";
import { trackHeading } from "./sentences.ts";
import { advantage, averageMisses, directionCalls, monthlyMisses } from "./statistics.ts";

// tests/test_stats.py checks the assistant's Python against the same file, so both always show the same figures.
interface Case {
  forecasts: [string, number, number, number][];
  expected: {
    count: number; verdict: string; average_miss?: { lgbm: number; naive: number }; lgbm_closer: number; ties: number;
    months: [string, number, number, number][]; advantage: number; interval: [number, number] | null;
    direction: { count: number; right: number; constant: ["up" | "down", number] };
  };
}
const { cases } = JSON.parse(readFileSync(resolve(import.meta.dirname, "../../../tests/fixtures/track_record.json"), "utf8")) as { cases: Record<string, Case> };

test.each(Object.entries(cases))("G3 shared file: %s", (_, { forecasts, expected }) => {
  if (!expected.average_miss) {
    expect(trackHeading(advantage([]))).toBe(expected.verdict);
    return;
  }
  const { settled } = buildDataset(forecasts.map(([madeOn, naive, lgbm, actual]) => ({ madeOn, naive, lgbm, ensemble: null, actual, range: null })));
  const misses = averageMisses(settled), lead = advantage(settled);
  expect(trackHeading(lead)).toBe(expected.verdict);
  expect(misses).toMatchObject({ count: expected.count, lgbmCloser: expected.lgbm_closer, ties: expected.ties });
  expect(misses?.lgbm).toBeCloseTo(expected.average_miss.lgbm, 4);
  expect(misses?.naive).toBeCloseTo(expected.average_miss.naive, 4);
  expect(lead?.average).toBeCloseTo(expected.advantage, 4);
  if (expected.interval === null) expect(lead?.interval).toBeNull();
  else {
    expect(lead?.interval?.low).toBeCloseTo(expected.interval[0], 2);
    expect(lead?.interval?.high).toBeCloseTo(expected.interval[1], 2);
  }
  const months = monthlyMisses(settled);
  expect(months.map(month => [month.month.slice(0, 7), month.count])).toEqual(expected.months.map(month => month.slice(0, 2)));
  months.forEach((month, i) => {
    expect(month.lgbm).toBeCloseTo(expected.months[i]?.[2] ?? NaN, 4);
    expect(month.naive).toBeCloseTo(expected.months[i]?.[3] ?? NaN, 4);
  });
  const [call, right] = expected.direction.constant;
  expect(directionCalls(settled)).toEqual({ count: expected.direction.count, right: expected.direction.right, constant: { call, right } });
});
