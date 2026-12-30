import { Legend, LineChart, linePath } from "../../components/LineChart.tsx";
import type { Dataset } from "../../domain/dataset.ts";
import { count, percent, rowDate, shortDate } from "../../domain/format.ts";
import { ERROR_LIMIT, ROLLING_WINDOW } from "../../domain/settings.ts";
import { rollingError } from "../../domain/statistics.ts";
import { sessionsIn, type PeriodId } from "../periods.ts";

interface Props { data: Dataset; period: PeriodId; checkedOn: string | null }

/** LightGBM's and no change's average error over time, with the limit. */
export function RollingErrorChart({ data, period, checkedOn }: Props) {
  const all = rollingError(data);
  const last = all.at(-1), first = all[0];
  if (!first || !last) {
    return <p className="note readout">This line needs {ROLLING_WINDOW} results. There {data.settled.length === 1 ? "is" : "are"} {count(data.settled.length, "result")} so far.</p>;
  }
  const size = sessionsIn(period);
  const start = size ? Math.max(first.index, last.index - size) : first.index;
  const points = all.filter(point => point.index >= start);
  const at = new Map(points.map(point => [point.index, point]));
  const dateAt = (index: number) => shortDate(data.sessions[index] ?? data.lastClose);
  // A check early on one day covers the results of the sessions before it.
  const covered = checkedOn === null ? -1 : data.sessions.findLastIndex(day => day < checkedOn);
  const isInView = checkedOn !== null && covered >= start && covered <= last.index && data.sessions[last.index + 1] !== undefined && checkedOn <= (data.sessions[last.index + 1] ?? "");

  function readout(index: number | null, canHover: boolean) {
    if (index === null) return `${canHover ? "Point at" : "Tap"} a day to read both errors.`;
    const point = at.get(index), day = rowDate(data.sessions[index] ?? data.lastClose);
    return point ? `${day}: LightGBM ${percent(point.lgbm)}, no change ${percent(point.naive)}.` : `${day}: no result that day.`;
  }

  return (
    <>
      <LineChart start={start} end={last.index} dateAt={dateAt} readout={readout} tickFormat={value => `${value}%`}
        values={[...points.flatMap(point => [point.lgbm, point.naive]), ERROR_LIMIT, 0]}
        ownDates={isInView ? [{ index: covered, label: dateAt(covered) }] : []}
        label={`Average error over the last ${ROLLING_WINDOW} results, from ${dateAt(start)} to ${dateAt(last.index)}. At the end LightGBM is at ${percent(last.lgbm)} and no change at ${percent(last.naive)}. The limit is ${ERROR_LIMIT}%.`}>
        {plot => (
          <>
            <line className="limit-line" x1={0} x2={plot.right} y1={plot.y(ERROR_LIMIT)} y2={plot.y(ERROR_LIMIT)} />
            {isInView && <line className="crosshair" x1={plot.x(covered)} x2={plot.x(covered)} y1={plot.top} y2={plot.bottom} />}
            <path className="path-line is-naive" d={linePath(points.map(point => ({ index: point.index, value: point.naive })), plot)} />
            <path className="path-line is-lgbm" d={linePath(points.map(point => ({ index: point.index, value: point.lgbm })), plot)} />
          </>
        )}
      </LineChart>
      <Legend items={[
        { label: "LightGBM", icon: <path className="path-line is-lgbm" d="M1 6H21" /> },
        { label: "No change", icon: <path className="path-line is-naive" d="M1 6H21" /> },
        { label: `Limit ${ERROR_LIMIT}%`, icon: <path className="limit-line" d="M1 6H21" /> },
        ...(isInView ? [{ label: "Results covered by the chosen check", icon: <path className="crosshair" d="M11 0V12" /> }] : [])
      ]} />
    </>
  );
}
