import { addDays, isSession } from "./calendar.ts";
import { cents } from "./format.ts";
import { HORIZON, PRODUCTION_START } from "./settings.ts";

export type ModelId = "lgbm" | "ensemble" | "naive";
export interface PriceRange { level: number; low: number; high: number }

/** One day's forecasts. `naive` is the close that day, because "no change" forecasts exactly that. */
export interface ForecastRecord {
  madeOn: string;
  naive: number;
  lgbm: number;
  ensemble: number | null;
  actual: number | null;
  range: PriceRange | null;
  source?: string;       // "live", "late" for a missed day, or "backtest". Missing in older data.
}

export interface Forecast extends ForecastRecord {
  index: number;
  from: number;          // positions in Dataset.sessions
  to: number;
  due: string;
  settled: boolean;
  misses: Record<ModelId, number | null>;   // forecast minus real price
  closer: "lgbm" | "naive" | "tie" | null;
  isLive: boolean;
}

export interface SettledForecast extends Forecast { actual: number; misses: { lgbm: number; naive: number; ensemble: number | null } }

export interface Dataset {
  sessions: string[];
  forecasts: Forecast[];
  closes: (number | null)[];      // one per session
  settled: SettledForecast[];
  lastClose: string;
  byDue: Map<number, Forecast>;
  averageMiss: number | null;     // LightGBM's, over the settled forecasts
  backtests: number;              // settled forecasts that were filled in afterwards
}

export const MODELS: { id: ModelId; name: string; role: string }[] = [
  { id: "lgbm", name: "LightGBM", role: "Main model" },
  { id: "ensemble", name: "Ensemble", role: "On trial" },
  { id: "naive", name: "No change", role: "The baseline to beat" }
];

const isSettled = (forecast: Forecast): forecast is SettledForecast => forecast.settled;

/** `records` must hold at least one day, oldest first. */
export function buildDataset(records: ForecastRecord[]): Dataset {
  const first = records[0], newest = records.at(-1);
  if (!first || !newest) throw new Error("There are no forecasts to show.");
  const madeDates = new Set(records.map(record => record.madeOn));
  const lastClose = newest.madeOn;
  const sessions: string[] = [];
  for (let day = first.madeOn, ahead = 0; ahead < HORIZON; day = addDays(day, 1)) {
    if (!madeDates.has(day) && !isSession(day)) continue;
    sessions.push(day);
    if (day > lastClose) ahead += 1;
  }
  const position = new Map(sessions.map((day, index) => [day, index]));
  const forecasts = records.map((record, index): Forecast => {
    const from = position.get(record.madeOn) ?? 0, to = from + HORIZON;
    const { actual } = record;
    const miss = (model: ModelId) => (actual !== null && record[model] !== null ? cents(record[model] - actual) : null);
    const misses = { lgbm: miss("lgbm"), ensemble: miss("ensemble"), naive: miss("naive") };
    const lead = misses.lgbm !== null && misses.naive !== null ? cents(Math.abs(misses.naive) - Math.abs(misses.lgbm)) : null;
    return {
      ...record, index, from, to, due: sessions[to] ?? lastClose, settled: actual !== null, misses,
      closer: lead === null ? null : lead > 0 ? "lgbm" : lead < 0 ? "naive" : "tie",
      isLive: record.source ? record.source === "live" : record.madeOn >= PRODUCTION_START
    };
  });
  const closes = new Array<number | null>(sessions.length).fill(null);
  for (const forecast of forecasts) if (forecast.settled) closes[forecast.to] = forecast.actual;
  for (const forecast of forecasts) closes[forecast.from] = forecast.naive;
  const settled = forecasts.filter(isSettled);
  return {
    sessions, forecasts, closes, settled, lastClose,
    byDue: new Map(forecasts.map(forecast => [forecast.to, forecast])),
    averageMiss: settled.length ? settled.reduce((sum, forecast) => sum + Math.abs(forecast.misses.lgbm), 0) / settled.length : null,
    backtests: settled.filter(forecast => !forecast.isLive).length
  };
}
