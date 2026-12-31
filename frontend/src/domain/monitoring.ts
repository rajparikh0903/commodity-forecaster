import { DRIFT_LIMIT, ERROR_LIMIT } from "./settings.ts";

/** One day's checks. Errors and drift are percentages. Null means that check did not run or had nothing to measure. */
export interface Check {
  checkedOn: string;
  lgbm: number | null;
  naive: number | null;
  errorAlarm: boolean | null;
  drift: number | null;
  driftAlarm: boolean | null;
}
export interface MonitoringData {
  checks: Check[];                 // one per day, oldest first
  lastRetrain: string | null;      // starts the wait before the next one
  earlierRetrain: string | null;   // from before the wait was counted, when there is no lastRetrain
  range: { scored: number; inside: number };
}

export type Result = "none" | "error" | "drift" | "both";
export const resultOf = (check: Check): Result =>
  check.errorAlarm ? (check.driftAlarm ? "both" : "error") : check.driftAlarm ? "drift" : "none";

export const RESULT_LABEL: Record<Result, string> = { none: "No alarm", error: "Error alarm", drift: "Drift alarm", both: "Both alarms" };

// The same rules as check_error.py and check_drift.py: exactly 3% is still fine, exactly 50% is an alarm.
export const errorTooHigh = (check: Check) => check.lgbm !== null && check.lgbm > ERROR_LIMIT;
export const errorLosesToNaive = (check: Check) => check.lgbm !== null && check.naive !== null && check.lgbm > check.naive;
export const driftTooHigh = (check: Check) => check.drift !== null && check.drift >= DRIFT_LIMIT;
