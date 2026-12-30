import type { ForecastRecord, PriceRange } from "../domain/dataset.ts";
import { getJson, isObject, isPrice } from "./client.ts";

export interface NewestRange { madeOn: string; range: PriceRange }

/** The newest forecast's price range, or null when there is none that can be used. */
export function rangeFromApi(body: unknown): NewestRange | null {
  if (!isObject(body) || typeof body.made_on !== "string" || !isObject(body.range)) return null;
  const { low, high, level } = body.range;
  if (!isPrice(low) || !isPrice(high) || !isPrice(level) || low >= high || level >= 1) return null;
  return { madeOn: body.made_on, range: { low, high, level } };
}

/** Adds the range to the newest forecast, only when it belongs to that day. */
export function withRange(records: ForecastRecord[], newest: NewestRange | null | undefined): ForecastRecord[] {
  const last = records.at(-1);
  if (!newest || !last || last.madeOn !== newest.madeOn) return records;
  return [...records.slice(0, -1), { ...last, range: newest.range }];
}

export const fetchNewestRange = async (signal?: AbortSignal) => rangeFromApi(await getJson("/forecast", signal));
