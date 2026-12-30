import { Legend, LineChart, linePath } from "../../components/LineChart.tsx";
import { MODELS, type Dataset, type Forecast } from "../../domain/dataset.ts";
import { dollars, rowDate, shortDate } from "../../domain/format.ts";
import { verdict } from "../../domain/sentences.ts";
import { COMMODITY, HORIZON } from "../../domain/settings.ts";
import { sessionsIn, type PeriodId } from "../periods.ts";

interface Props { data: Dataset; forecast: Forecast; period: PeriodId; onOpen: (madeOn: string) => void }

/** The daily close, with the open forecast drawn from its start to its due date. */
export function ForecastChart({ data, forecast, period, onOpen }: Props) {
  const size = sessionsIn(period), last = data.sessions.length - 1;
  const end = size ? Math.min(last, Math.max(forecast.to + 4, Math.min(size, last))) : last;
  const start = size ? Math.max(0, end - size - HORIZON) : 0;
  const dateAt = (index: number) => shortDate(data.sessions[index] ?? data.lastClose);
  const past = data.forecasts.filter(item => item !== forecast && item.to >= start && item.to <= end);
  const models = MODELS.flatMap(({ id, name }) => (forecast[id] === null ? [] : [{ id, name, value: forecast[id] }]));
  const closes = data.closes.slice(start, end + 1).map((value, i) => ({ index: start + i, value }));
  const lastShown = data.sessions[end] ?? data.lastClose;

  function readout(index: number | null, canHover: boolean) {
    const day = index === null ? undefined : data.sessions[index];
    if (index === null || !day) return `${canHover ? "Point at a day to read it, or click" : "Tap a day"} to open the forecast due that day.`;
    const close = data.closes[index] ?? null, due = data.byDue.get(index);
    return `${rowDate(day)}: ${close === null ? "no close yet" : `closed at ${dollars(close)}`}${due ? `, LightGBM forecast ${dollars(due.lgbm)}` : ", no forecast due"}.`;
  }

  return (
    <>
      <LineChart start={start} end={end} dateAt={dateAt} readout={readout}
        values={[...closes.flatMap(point => (point.value === null ? [] : [point.value])), ...past.map(item => item.lgbm), ...models.map(model => model.value)]}
        ownDates={[{ index: forecast.from, label: shortDate(forecast.madeOn) }, { index: forecast.to, label: shortDate(forecast.due) }]}
        shaded={{ from: forecast.from, to: forecast.to }}
        label={`${COMMODITY.name} closes from ${dateAt(start)} to ${shortDate(data.lastClose < lastShown ? data.lastClose : lastShown)}, with the open forecast drawn from ${shortDate(forecast.madeOn)} to ${shortDate(forecast.due)}. ${verdict(forecast, data.averageMiss)}`}
        onPick={index => { const due = data.byDue.get(index); if (due) onOpen(due.madeOn); }}>
        {plot => (
          <>
            {past.map(item => <circle key={item.madeOn} className="past" cx={plot.x(item.to)} cy={plot.y(item.lgbm)} r={3} />)}
            <path className="close-line" d={linePath(closes, plot)} />
            {[...models].reverse().map(({ id, value }) => (
              <g key={id}>
                <path className={`path-line is-${id}`} d={`M${plot.x(forecast.from)} ${plot.y(forecast.naive)}L${plot.x(forecast.to)} ${plot.y(value)}`} />
                {id === "naive"
                  ? <rect className="end is-naive" x={plot.x(forecast.to) - 6} y={plot.y(value) - 6} width={12} height={12} rx={2} />
                  : <circle className={`end is-${id}`} cx={plot.x(forecast.to)} cy={plot.y(value)} r={6} />}
              </g>
            ))}
          </>
        )}
      </LineChart>
      <Legend items={[
        { label: "Close", icon: <path className="close-line" d="M1 6H21" /> },
        ...models.map(({ id, name }) => ({ label: name, icon: <path className={`path-line is-${id}`} d="M1 6H21" /> })),
        { label: "Other LightGBM forecasts, at their due date", icon: <circle className="past" cx={11} cy={6} r={3} /> }
      ]} />
    </>
  );
}
