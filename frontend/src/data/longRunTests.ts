import results from "../../../evaluation/results.json";
import { MODELS } from "../domain/dataset.ts";

const { accuracy } = results.gold;

// The scripts in evaluation/ write these figures. The assistant reads the same file, and the README is tested against it.
// Edge: how much smaller the average error is than no change's, in percent.
export const LONG_RUN_TESTS = {
  dataUntil: accuracy.data_until,
  results: accuracy.results.map(test => ({
    model: test.model as "lgbm" | "ensemble",
    name: MODELS.find(model => model.id === test.model)?.name ?? test.model,
    period: `${test.first_year} to ${test.last_year}`, edge: test.edge_percent, luck: test.luck_percent
  }))
};
