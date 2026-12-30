// Typed in from "How good are the models?" in the README, and updated by hand when those tests are run again.
// Edge: how much smaller the average error is than no change's, in percent.
export const LONG_RUN_TESTS = {
  dataUntil: "2026-12-18",
  results: [
    { model: "lgbm", name: "LightGBM", period: "2012 to 2026", edge: -4.5, luck: 8 },
    { model: "ensemble", name: "Ensemble", period: "2012 to 2026", edge: 0.4, luck: 3 },
    { model: "lgbm", name: "LightGBM", period: "2024 to 2026", edge: 2.1, luck: 3 },
    { model: "ensemble", name: "Ensemble", period: "2024 to 2026", edge: 1.8, luck: 2 }
  ]
} as const;
