import { useState, type MouseEvent, type ReactNode } from "react";
import { whole } from "../domain/format.ts";
import { useMediaQuery, useWidth } from "./hooks.ts";
import { niceTicks } from "./scaleMath.ts";

export interface Plot { x: (index: number) => number; y: (value: number) => number; top: number; bottom: number; right: number }

interface Props {
  /** First and last position on the time axis. */
  start: number;
  end: number;
  /** Every value that must fit. */
  values: number[];
  dateAt: (index: number) => string;
  /** Dates that are always labelled. The first one is left out when the two are close together. */
  ownDates: { index: number; label: string }[];
  /** A shaded stretch of time. */
  shaded?: { from: number; to: number };
  label: string;
  /** The line of text above the chart, for the day under the pointer or for none. */
  readout: (index: number | null, canHover: boolean) => string;
  onPick?: (index: number) => void;
  tickFormat?: (value: number) => string;
  children: (plot: Plot) => ReactNode;
}

/** A frame for lines over time: grid, dates, and a day you can point at. The lines are drawn by `children`. */
export function LineChart({ start, end, values, dateAt, ownDates, shaded, label, readout, onPick, tickFormat = whole, children }: Props) {
  const [box, width] = useWidth<HTMLDivElement>();
  const [pointedAt, setPointedAt] = useState<number | null>(null);
  const canHover = useMediaQuery("(hover: hover)");
  const hovered = pointedAt !== null && pointedAt >= start && pointedAt <= end ? pointedAt : null;

  const height = width < 560 ? 260 : 280, top = 12, bottom = height - 28, right = width - 56;
  const smallest = Math.min(...values), largest = Math.max(...values);
  const pad = (largest - smallest) * 0.06 || Math.abs(largest) * 0.06 || 1;
  const low = smallest - pad, high = largest + pad;
  const x = (index: number) => 8 + ((index - start) / Math.max(1, end - start)) * (right - 20);
  const y = (value: number) => bottom - ((value - low) / (high - low)) * (bottom - top);

  const nearest = (event: MouseEvent<SVGSVGElement>) => {
    const left = event.clientX - event.currentTarget.getBoundingClientRect().left;
    const index = Math.round(start + ((left - 8) / (right - 20)) * (end - start));
    return Math.min(end, Math.max(start, index));
  };

  // Evenly spaced dates, leaving room for the labels that are always there.
  const every = Math.max(1, Math.ceil((end - start) / Math.max(2, Math.floor(width / 110))));
  const dates: number[] = [];
  for (let index = start; index <= end; index += every) if (!ownDates.some(own => Math.abs(x(own.index) - x(index)) < 62)) dates.push(index);
  const [firstOwn, secondOwn] = ownDates;
  const isTight = firstOwn && secondOwn && x(secondOwn.index) - x(firstOwn.index) < 62;
  const labelled = isTight ? [secondOwn] : ownDates;

  return (
    <>
      <p className="note readout">{readout(hovered, canHover)}</p>
      <div className="chart" ref={box}>
        {width > 0 && (
          <svg role="img" aria-label={label} viewBox={`0 0 ${width} ${height}`} height={height} className={onPick ? undefined : "is-still"}
            onPointerMove={event => setPointedAt(nearest(event))} onPointerLeave={() => setPointedAt(null)}
            onClick={onPick && (event => onPick(nearest(event)))}>
            {shaded && <rect className="window" x={x(shaded.from)} y={top} width={x(shaded.to) - x(shaded.from)} height={bottom - top} />}
            {niceTicks(low, high, 4).map(tick => (
              <g key={tick}>
                <line className="grid-line" x1={0} x2={right} y1={y(tick)} y2={y(tick)} />
                <text x={width} y={y(tick) + 4} textAnchor="end">{tickFormat(tick)}</text>
              </g>
            ))}
            {dates.map(index => <text key={index} x={Math.max(x(index), 0)} y={height - 8} textAnchor={index === start ? "start" : "middle"}>{dateAt(index)}</text>)}
            {labelled.map(own => <text key={own.index} className="is-word" x={Math.min(Math.max(x(own.index), 22), width - 24)} y={height - 8} textAnchor="middle">{own.label}</text>)}
            {children({ x, y, top, bottom, right })}
            {hovered !== null && <line className="crosshair" x1={x(hovered)} x2={x(hovered)} y1={top} y2={bottom} />}
          </svg>
        )}
      </div>
    </>
  );
}

/** An SVG path through the points, broken wherever a value is missing. */
export function linePath(points: { index: number; value: number | null }[], plot: Plot) {
  let path = "", pen = "M";
  for (const { index, value } of points) {
    if (value === null) { pen = "M"; continue; }
    path += `${pen}${plot.x(index).toFixed(1)} ${plot.y(value).toFixed(1)}`;
    pen = "L";
  }
  return path;
}

export function Legend({ items }: { items: { label: string; icon: ReactNode }[] }) {
  return (
    <ul className="legend">
      {items.map(item => <li key={item.label}><svg width={22} height={12} aria-hidden="true">{item.icon}</svg>{item.label}</li>)}
    </ul>
  );
}
