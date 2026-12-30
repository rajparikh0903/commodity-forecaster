import type { ReactNode } from "react";
import type { ModelId } from "../domain/dataset.ts";
import { whole } from "../domain/format.ts";
import { useWidth } from "./hooks.ts";
import { niceTicks } from "./scaleMath.ts";

export interface ScaleRow {
  id: string;
  name: string;
  small?: string;
  marks: { tone: ModelId; value: number }[];
  /** Where the line to the first mark starts. */
  from?: number;
  spread?: { low: number; high: number; isRange?: boolean };
  cells: [string, string];
}

interface Props {
  label: string;
  headings: [string, string, string];
  rows: ScaleRow[];
  /** One value every row is compared with, drawn through all rows. */
  reference?: { value: number; label: string };
  /** Fixed ends, for shares. Otherwise the scale fits the values. */
  domain?: { low: number; high: number };
  minimumPad?: number;
  axisFormat?: (value: number) => string;
  note?: ReactNode;
}

/** Marks, limits and ranges on one shared scale. Every number is also in the table's text cells. */
export function Scale({ label, headings, rows, reference, domain, minimumPad = 4, axisFormat = whole, note }: Props) {
  const [box, width] = useWidth<HTMLTableSectionElement>();
  const values = rows.flatMap(row => [
    ...row.marks.map(mark => mark.value), ...(row.from === undefined ? [] : [row.from]), ...(row.spread ? [row.spread.low, row.spread.high] : [])
  ]);
  if (reference) values.push(reference.value);
  const smallest = Math.min(...values), largest = Math.max(...values);
  const pad = Math.max((largest - smallest) * 0.08, minimumPad);
  const low = domain?.low ?? smallest - pad, high = domain?.high ?? largest + pad;
  const at = (value: number) => ((value - low) / (high - low)) * 100;
  const span = (from: number, to: number) => ({ left: `${Math.min(at(from), at(to))}%`, width: `${Math.abs(at(to) - at(from))}%` });
  const ticks = niceTicks(low, high, width < 600 ? 3 : 5);
  const lines = (
    <>
      {ticks.map(tick => <span key={tick} className="tick" style={{ left: `${at(tick)}%` }} />)}
      {reference && <span className="reference" style={{ left: `${at(reference.value)}%` }} />}
    </>
  );
  const share = reference ? at(reference.value) : 0;
  return (
    <div className="scale">
      {/* The roles are repeated because the CSS grid removes them in some browsers. */}
      <table role="table" aria-label={label}>
        <thead role="rowgroup">
          <tr role="row">
            <th role="columnheader" scope="col">{headings[0]}</th>
            <td role="cell" className="track">
              {reference && <span className="reference-label" style={share > 60 ? { right: `${100 - share}%` } : { left: `${share}%` }}>{reference.label}</span>}
            </td>
            <th role="columnheader" scope="col" className="value">{headings[1]}</th>
            <th role="columnheader" scope="col" className="value">{headings[2]}</th>
          </tr>
        </thead>
        <tbody role="rowgroup" ref={box}>
          {rows.map(row => {
            const main = row.marks[0];
            return (
              <tr role="row" key={row.id}>
                <th role="rowheader" scope="row">{row.name}{row.small && <small>{row.small}</small>}</th>
                <td role="cell" className="track" aria-hidden="true">
                  {row.spread && <span className={row.spread.isRange ? "spread is-range" : "spread"} style={span(row.spread.low, row.spread.high)} />}
                  {lines}
                  {main && row.from !== undefined && <span className={`reach is-${main.tone}`} style={span(row.from, main.value)} />}
                  {[...row.marks].reverse().map(mark => <span key={mark.tone} className={`mark is-${mark.tone}`} style={{ left: `${at(mark.value)}%` }} />)}
                </td>
                <td role="cell" className="value figure">{row.cells[0]}</td>
                <td role="cell" className="value figure">{row.cells[1]}</td>
              </tr>
            );
          })}
          <tr className="axis-row" role="row" aria-hidden="true">
            <td />
            <td className="track axis">{ticks.map(tick => <span key={tick} className="figure" style={{ left: `${at(tick)}%` }}>{axisFormat(tick)}</span>)}</td>
            <td />
            <td />
          </tr>
        </tbody>
      </table>
      {note && <p className="note scale-note">{note}</p>}
    </div>
  );
}
