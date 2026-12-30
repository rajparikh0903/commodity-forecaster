import type { Dataset, SettledForecast } from "./dataset.ts";
import { HORIZON, MINIMUM_FOR_INTERVAL, ROLLING_WINDOW } from "./settings.ts";

export const mean = (values: number[]) => values.reduce((sum, value) => sum + value, 0) / values.length;

export interface Misses { count: number; lgbm: number; naive: number; lgbmCloser: number; ties: number }

/** Average miss of LightGBM and of no change, or null when nothing has settled. */
export function averageMisses(settled: SettledForecast[]): Misses | null {
  if (!settled.length) return null;
  return {
    count: settled.length,
    lgbm: mean(settled.map(forecast => Math.abs(forecast.misses.lgbm))),
    naive: mean(settled.map(forecast => Math.abs(forecast.misses.naive))),
    lgbmCloser: settled.filter(forecast => forecast.closer === "lgbm").length,
    ties: settled.filter(forecast => forecast.closer === "tie").length
  };
}

export interface MonthResult extends Misses { month: string }

/** One entry per month in which forecasts were made and have settled, oldest first. */
export function monthlyMisses(settled: SettledForecast[]): MonthResult[] {
  const months = new Map<string, SettledForecast[]>();
  for (const forecast of settled) {
    const month = `${forecast.madeOn.slice(0, 7)}-01`;
    months.set(month, [...(months.get(month) ?? []), forecast]);
  }
  return [...months].flatMap(([month, list]) => {
    const misses = averageMisses(list);
    return misses ? [{ month, ...misses }] : [];
  });
}

/** Two-sided 95% point of Student's t, by the Cornish-Fisher expansion. Accurate to 4 decimals from 20 degrees of freedom. */
export function t95(degrees: number) {
  const z = 1.959963984540054;
  return z + (z ** 3 + z) / (4 * degrees)
    + (5 * z ** 5 + 16 * z ** 3 + 3 * z) / (96 * degrees ** 2)
    + (3 * z ** 7 + 19 * z ** 5 + 17 * z ** 3 - 15 * z) / (384 * degrees ** 3);
}

export interface Advantage { average: number; count: number; interval: { low: number; high: number } | null }

/**
 * How much smaller LightGBM's miss is than no change's, with a 95% interval.
 *
 * Forecasts made on neighbouring days share most of their five sessions, so they are not independent.
 * This is the Diebold-Mariano test with the small-sample correction of Harvey, Leybourne and Newbold,
 * which allows for that overlap.
 */
export function advantage(settled: SettledForecast[]): Advantage | null {
  const leads = settled.map(forecast => Math.abs(forecast.misses.naive) - Math.abs(forecast.misses.lgbm));
  const n = leads.length;
  if (!n) return null;
  const average = mean(leads);
  if (n < MINIMUM_FOR_INTERVAL) return { average, count: n, interval: null };
  const covariance = (lag: number) => {
    let sum = 0;
    for (let i = lag; i < n; i += 1) sum += ((leads[i] ?? 0) - average) * ((leads[i - lag] ?? 0) - average);
    return sum / n;
  };
  const lags = Array.from({ length: HORIZON - 1 }, (_, i) => i + 1);
  let variance = covariance(0) + 2 * lags.reduce((sum, lag) => sum + covariance(lag), 0);
  // The plain sum can come out below zero. Fading weights cannot.
  if (variance <= 0) variance = covariance(0) + 2 * lags.reduce((sum, lag) => sum + (1 - lag / HORIZON) * covariance(lag), 0);
  const correction = (n + 1 - 2 * HORIZON + (HORIZON * (HORIZON - 1)) / n) / n;
  const reach = t95(n - 1) * Math.sqrt(Math.max(variance, 0) / n / correction);
  return { average, count: n, interval: { low: average - reach, high: average + reach } };
}

export interface Direction { count: number; right: number; constant: { call: "up" | "down"; right: number } | null }

/** How often LightGBM called up or down correctly, beside always making the call that was right more often. */
export function directionCalls(settled: SettledForecast[]): Direction {
  const moved = settled.filter(forecast => forecast.actual !== forecast.naive);
  const up = moved.filter(forecast => forecast.actual > forecast.naive).length;
  const down = moved.length - up;
  return {
    count: moved.length,
    right: moved.filter(forecast => Math.sign(forecast.lgbm - forecast.naive) === Math.sign(forecast.actual - forecast.naive)).length,
    constant: moved.length ? (up > down ? { call: "up", right: up } : { call: "down", right: down }) : null
  };
}

export interface RollingPoint { index: number; lgbm: number; naive: number }

/** Average error in percent over the last 20 results, at each due date, the same way check_error.py does it. */
export function rollingError(data: Dataset): RollingPoint[] {
  const errors = data.settled.map(({ to, actual, misses }) => ({
    index: to, lgbm: (Math.abs(misses.lgbm) / actual) * 100, naive: (Math.abs(misses.naive) / actual) * 100
  }));
  return errors.slice(ROLLING_WINDOW - 1).map((last, i) => {
    const recent = errors.slice(i, i + ROLLING_WINDOW);
    return { index: last.index, lgbm: mean(recent.map(item => item.lgbm)), naive: mean(recent.map(item => item.naive)) };
  });
}

/** Settled forecasts of the ensemble, which count towards its trial. */
export const ensembleScored = (settled: SettledForecast[]) => settled.filter(forecast => forecast.misses.ensemble !== null).length;
