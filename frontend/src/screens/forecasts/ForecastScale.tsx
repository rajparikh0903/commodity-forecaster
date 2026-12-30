import { Scale } from "../../components/Scale.tsx";
import { MODELS, type Forecast } from "../../domain/dataset.ts";
import { cents, price, signed } from "../../domain/format.ts";

interface Props { forecast: Forecast; averageMiss: number | null; settledCount: number }

/** Every model on one price scale, beside the real price or the last close. */
export function ForecastScale({ forecast, averageMiss, settledCount }: Props) {
  const reference = forecast.actual ?? forecast.naive;
  const usualMiss = forecast.settled ? null : averageMiss;
  const { range } = forecast;
  const rows = MODELS.flatMap(model => {
    const value = forecast[model.id];
    if (value === null) return [];
    return [{
      id: model.id, name: model.name, small: model.role, marks: [{ tone: model.id, value }], from: reference,
      spread: model.id === "lgbm" && usualMiss !== null ? { low: value - usualMiss, high: value + usualMiss }
        : model.id === "ensemble" && range ? { low: range.low, high: range.high, isRange: true } : undefined,
      cells: [price(value), signed(cents(value - reference))] as [string, string]
    }];
  });
  const showRange = range !== null && forecast.ensemble !== null;
  return (
    <Scale label="Each model's forecast on one price scale, US dollars per troy ounce"
      headings={["Model", "Forecast", forecast.settled ? "Miss" : "Move"]} rows={rows}
      reference={{ value: reference, label: `${forecast.settled ? "Real price" : "Last close"} ${price(reference)}` }}
      note={(usualMiss !== null || showRange || forecast.settled) && (
        <>
          {usualMiss !== null && <><span className="key" />Average LightGBM miss over {settledCount} settled forecasts, either side. </>}
          {showRange && <><span className="key is-range" />Ensemble's {Math.round(range.level * 100)}% range, {price(range.low)} to {price(range.high)}.</>}
          {forecast.settled && "A plus sign means the forecast was too high."}
        </>
      )} />
  );
}
