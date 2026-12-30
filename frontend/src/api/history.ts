import { isPastDay, newYorkToday } from "../domain/calendar.ts";
import type { ForecastRecord } from "../domain/dataset.ts";
import { cents } from "../domain/format.ts";
import { ApiError, getJson, isObject, isPrice } from "./client.ts";

/** Turns the API's one-row-per-model list into one record per day, oldest first. Rows with unusable values are left out. */
export function recordsFromApi(rows: unknown, today = newYorkToday()): ForecastRecord[] {
  if (!Array.isArray(rows)) throw new ApiError("The API sent something other than a list of forecasts.");
  const days = new Map<string, Omit<ForecastRecord, "lgbm"> & { lgbm: number | null }>();
  for (const row of rows as unknown[]) {
    if (!isObject(row) || !isPastDay(row.made_on, today) || !isPrice(row.base_price) || !isPrice(row.pred_price)) continue;
    const day = days.get(row.made_on) ?? { madeOn: row.made_on, naive: cents(row.base_price), lgbm: null, ensemble: null, actual: null, range: null };
    if (typeof row.source === "string") day.source = row.source;
    if (row.model === "lgbm" || row.model === "ensemble") day[row.model] = cents(row.pred_price);
    if (isPrice(row.actual_price)) day.actual = cents(row.actual_price);
    days.set(row.made_on, day);
  }
  const records = [...days.values()].filter((day): day is ForecastRecord => day.lgbm !== null).sort((a, b) => (a.madeOn < b.madeOn ? -1 : 1));
  if (!records.length) throw new ApiError("The API has no forecasts.");
  return records;
}

/** Refuses live data that is older or shorter than the saved copy. */
export function checkNotOlder(records: ForecastRecord[], saved: ForecastRecord[]) {
  // /history returns at most 1,000 rows, which is about 300 days with three models
  if ((records.at(-1)?.madeOn ?? "") < (saved.at(-1)?.madeOn ?? "") || records.length < Math.min(saved.length, 300)) {
    throw new ApiError("The live data is older or less complete than the saved copy.");
  }
  return records;
}

export const fetchHistory = async (saved: ForecastRecord[], signal?: AbortSignal) =>
  checkNotOlder(recordsFromApi(await getJson("/history?limit=1000", signal)), saved);
