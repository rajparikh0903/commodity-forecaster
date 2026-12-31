import { isPastDay, addDays, newYorkToday } from "../domain/calendar.ts";
import type { Check, MonitoringData } from "../domain/monitoring.ts";
import { ApiError, getJson, isObject } from "./client.ts";

const amount = (value: unknown) => (typeof value === "number" && Number.isFinite(value) && value >= 0 ? value : null);
const flag = (value: unknown) => (typeof value === "boolean" ? value : null);
const whole = (value: unknown) => (Number.isInteger(value) && (value as number) >= 0 ? (value as number) : 0);

export function monitoringFromApi(body: unknown, today = newYorkToday()): MonitoringData {
  if (!isObject(body) || !Array.isArray(body.checks)) throw new ApiError("The API sent something other than monitoring results.");
  const checks = new Map<string, Check>();
  for (const row of body.checks as unknown[]) {
    // The checks are dated in UTC, which can be one day ahead of New York.
    if (!isObject(row) || !isPastDay(row.checked_on, addDays(today, 1))) continue;
    const drift = amount(row.drift_share);
    checks.set(row.checked_on, {
      checkedOn: row.checked_on, lgbm: amount(row.lgbm_mape), naive: amount(row.naive_mape), errorAlarm: flag(row.error_alarm),
      drift: drift === null || drift > 1 ? null : drift * 100, driftAlarm: flag(row.drift_alarm)
    });
  }
  const range = isObject(body.range) ? { scored: whole(body.range.scored), inside: whole(body.range.inside) } : { scored: 0, inside: 0 };
  return {
    checks: [...checks.values()].sort((a, b) => (a.checkedOn < b.checkedOn ? -1 : 1)),
    lastRetrain: isPastDay(body.last_retrain, today) ? body.last_retrain : null,
    earlierRetrain: isPastDay(body.earlier_retrain, today) ? body.earlier_retrain : null,
    range: range.inside <= range.scored ? range : { scored: 0, inside: 0 }
  };
}

export async function fetchMonitoring(signal?: AbortSignal) {
  try {
    return monitoringFromApi(await getJson("/monitoring", signal));
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) throw new ApiError("The API does not offer monitoring results yet.", 404);
    throw error;
  }
}
