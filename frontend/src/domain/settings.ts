// Copies of settings that live in the Python project. settings.test.ts fails if either side changes alone.

export const HORIZON = 5;                 // common.py: trading sessions ahead
export const ROLLING_WINDOW = 20;         // settings.yaml: monitoring.rolling_window_days
export const ERROR_LIMIT = 3;             // commodities/gold.yaml: retrain_threshold, as a percentage
export const DRIFT_LIMIT = 50;            // settings.yaml: monitoring.drift_share_threshold, as a percentage
export const RETRAIN_WAIT = 20;           // settings.yaml: monitoring.retrain_wait_days
export const RANGE_LEVEL = 80;            // settings.yaml: ensemble.range_level, as a percentage
export const TAKEOVER_DAYS = 120;         // settings.yaml: ensemble.takeover_days

// Forecasts made before this day were filled in afterwards, so they are backtests.
// Used only when the data does not say how a forecast was made.
export const PRODUCTION_START = "2026-12-18";

export const MINIMUM_FOR_INTERVAL = 30;   // with fewer results an interval says nothing useful
export const COMMODITY = { id: "gold", name: "Gold", unit: "USD per ounce" } as const;
