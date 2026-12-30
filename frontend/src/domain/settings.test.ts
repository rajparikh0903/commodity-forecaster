import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { expect, test } from "vitest";
import { parse } from "yaml";
import * as settings from "./settings.ts";

const root = resolve(import.meta.dirname, "../../..");

test("L13 the copied settings match common.py, settings.yaml and gold.yaml", () => {
  const common = readFileSync(resolve(root, "common.py"), "utf8");
  const yaml = parse(readFileSync(resolve(root, "configs/settings.yaml"), "utf8")) as Record<string, Record<string, number>>;
  const gold = parse(readFileSync(resolve(root, "configs/commodities/gold.yaml"), "utf8")) as Record<string, unknown>;
  const monitoring = yaml.monitoring ?? {}, ensemble = yaml.ensemble ?? {};
  expect(settings.HORIZON).toBe(Number(/^HORIZON = (\d+)/m.exec(common)?.[1]));
  expect(settings.COMMODITY.id).toBe((yaml.active_commodities as unknown as string[])[0]);
  expect(settings.PRODUCTION_START).toBe(/^LIVE_SINCE = "([\d-]+)"/m.exec(common)?.[1]);
  expect(settings.ROLLING_WINDOW).toBe(monitoring.rolling_window_days);
  expect(settings.ERROR_LIMIT / 100).toBe(gold.retrain_threshold);
  expect(settings.DRIFT_LIMIT / 100).toBe(monitoring.drift_share_threshold);
  expect(settings.RETRAIN_WAIT).toBe(monitoring.retrain_wait_days);
  expect(settings.RANGE_LEVEL / 100).toBe(ensemble.range_level);
  expect(settings.TAKEOVER_DAYS).toBe(ensemble.takeover_days);
});

test("G16 the long-run results come from evaluation/results.json", async () => {
  const { LONG_RUN_TESTS } = await import("../data/longRunTests.ts");
  expect(LONG_RUN_TESTS.dataUntil).toMatch(/^20\d\d-\d\d-\d\d$/);
  const readme = readFileSync(resolve(root, "README.md"), "utf8");
  for (const period of ["2012 to 2026", "2024 to 2026"]) {
    const cells = (start: string) => readme.split("\n").find(line => line.startsWith(start))?.split("|").map(cell => Number.parseFloat(cell)) ?? [];
    const edge = cells(`| Edge, ${period}`), luck = cells(`| Chance of an edge this good by luck, ${period}`);
    const ours = (model: string) => LONG_RUN_TESTS.results.find(test => test.model === model && test.period === period);
    expect([ours("lgbm")?.edge, ours("ensemble")?.edge]).toEqual([edge[2], edge[3]]);
    expect([ours("lgbm")?.luck, ours("ensemble")?.luck]).toEqual([luck[2], luck[3]]);
  }
});
