import { useForecastData } from "../../api/queries.ts";
import { useTitle } from "../../components/hooks.ts";
import { Scale, type ScaleRow } from "../../components/Scale.tsx";
import { Segments } from "../../components/Segments.tsx";
import { StateMessage } from "../../components/StateMessage.tsx";
import { known, useAddress } from "../../components/view.ts";
import { LONG_RUN_TESTS } from "../../data/longRunTests.ts";
import { count, dollars, fullDate, monthName, price, signed, signedPercent } from "../../domain/format.ts";
import { directionSentence, trackHeading, trackVerdict } from "../../domain/sentences.ts";
import { TAKEOVER_DAYS } from "../../domain/settings.ts";
import { advantage, averageMisses, directionCalls, ensembleScored, monthlyMisses, type Advantage, type Direction, type Misses, type MonthResult } from "../../domain/statistics.ts";

const FILTERS = [{ id: "all", label: "All" }, { id: "live", label: "Live" }, { id: "backtests", label: "Backtests" }] as const;

export function TrackRecordScreen() {
  const { data } = useForecastData();
  const { params, go } = useAddress();
  const filter = known(FILTERS, params.get("show"));
  useTitle("Track record");

  const settled = data.settled.filter(forecast => filter === "all" || forecast.isLive === (filter === "live"));
  const live = data.settled.length - data.backtests;
  const misses = averageMisses(settled), lead = advantage(settled);

  return (
    <main className="screen is-single">
      <article className="sheet" id="sheet" tabIndex={-1} aria-labelledby="sheet-heading">
        <div className="sheet-head">
          <div>
            <h1 id="sheet-heading">{trackHeading(lead)}</h1>
            <p className="note">{count(live, "live result")} and {count(data.backtests, "backtest")}. Backtests were filled in later, as if made on the day.</p>
          </div>
          <Segments label="Show results" options={FILTERS} value={filter} onChange={show => go({ show: show === "all" ? null : show })} />
        </div>
        {misses && lead ? (
          <>
            <p className="verdict" aria-live="polite">{trackVerdict(misses, lead)}</p>
            <AverageMiss misses={misses} />
            <AdvantageScale lead={lead} />
            <Months months={monthlyMisses(settled)} />
            <DirectionScale direction={directionCalls(settled)} />
          </>
        ) : (
          <StateMessage action={filter === "all" ? undefined : { label: "Show all results", onClick: () => go({ show: null }) }}>
            {filter === "backtests" ? "There are no backtests in this data." : "No settled forecasts yet. Each result arrives five sessions after its forecast."}
          </StateMessage>
        )}
        <LongRunTests />
        <EnsembleTrial scored={ensembleScored(data.settled)} />
      </article>
    </main>
  );
}

function AverageMiss({ misses }: { misses: Misses }) {
  const row = (id: "lgbm" | "naive", name: string, small: string, closer: number): ScaleRow => ({
    id, name, small, marks: [{ tone: id, value: misses[id] }], from: 0, cells: [price(misses[id]), `${closer}/${misses.count}`]
  });
  return (
    <section className="block">
      <h2>Average miss, in dollars</h2>
      <Scale label="Average miss of LightGBM and of no change, in US dollars" headings={["Model", "Miss", "Closer"]}
        domain={{ low: 0, high: Math.max(misses.lgbm, misses.naive, 1) * 1.08 }}
        rows={[row("lgbm", "LightGBM", "Main model", misses.lgbmCloser), row("naive", "No change", "The baseline to beat", misses.count - misses.lgbmCloser - misses.ties)]}
        note="Shorter is better. Closer counts the forecasts where that model had the smaller miss." />
    </section>
  );
}

function AdvantageScale({ lead }: { lead: Advantage }) {
  const { interval } = lead;
  return (
    <section className="block">
      <h2>LightGBM's advantage</h2>
      <p className="note">
        {interval
          ? `LightGBM's average miss is ${dollars(lead.average)} ${lead.average >= 0 ? "smaller" : "larger"} than no change's. The 95% interval runs from ${signed(interval.low)} to ${signed(interval.high)}. It allows for forecasts that overlap.`
          : `With ${count(lead.count, "result")} there are too few to work out an interval.`}
      </p>
      <Scale label="How much smaller LightGBM's average miss is, in US dollars" headings={interval ? ["Advantage", "Low end", "High end"] : ["Advantage", "Average", ""]}
        reference={{ value: 0, label: "No difference" }}
        rows={[{
          id: "advantage", name: signed(lead.average), small: "On average", marks: [{ tone: "lgbm", value: lead.average }], from: 0,
          spread: interval ?? undefined, cells: interval ? [signed(interval.low), signed(interval.high)] : [signed(lead.average), ""]
        }]}
        note={interval && <><span className="key" />95% interval. {interval.low <= 0 && interval.high >= 0 ? "It includes zero, so the advantage could be luck." : "It does not include zero."}</>} />
    </section>
  );
}

function Months({ months }: { months: MonthResult[] }) {
  return (
    <section className="block">
      <h2>Month by month</h2>
      <Scale label="Average miss per month, in US dollars" headings={["Made in", "LightGBM", "No change"]}
        domain={{ low: 0, high: Math.max(1, ...months.flatMap(month => [month.lgbm, month.naive])) * 1.08 }}
        rows={months.map(month => ({
          id: month.month, name: monthName(month.month), small: count(month.count, "forecast"),
          marks: [{ tone: "lgbm", value: month.lgbm }, { tone: "naive", value: month.naive }], from: month.naive, cells: [price(month.lgbm), price(month.naive)]
        }))}
        note={<><span className="dot is-lgbm" />LightGBM <span className="dot is-naive" />No change. The mark further left had the smaller average miss.</>} />
    </section>
  );
}

function DirectionScale({ direction }: { direction: Direction }) {
  const { count: total, right, constant } = direction;
  return (
    <section className="block">
      <h2>Up or down</h2>
      <p className="note">{directionSentence(direction)}</p>
      {constant && (
        <Scale label="Correct calls of the direction" headings={["Calls", "Right", "Share"]} domain={{ low: 0, high: total }}
          rows={[
            { id: "lgbm", name: "LightGBM", small: "Its own calls", marks: [{ tone: "lgbm", value: right }], from: 0, cells: [`${right}/${total}`, `${Math.round((right / total) * 100)}%`] },
            { id: "naive", name: `Always "${constant.call}"`, small: "Known only afterwards", marks: [{ tone: "naive", value: constant.right }], from: 0, cells: [`${constant.right}/${total}`, `${Math.round((constant.right / total) * 100)}%`] }
          ]} />
      )}
    </section>
  );
}

function LongRunTests() {
  return (
    <section className="block">
      <h2>Long-run tests</h2>
      <p className="note">Over 2012 to 2026 LightGBM did worse than no change, so a few good months prove little. These tests are run by hand, last on prices up to {fullDate(LONG_RUN_TESTS.dataUntil)}.</p>
      <Scale label="Edge over no change in the long-run tests, in percent" headings={["Model", "Edge", "Luck"]}
        reference={{ value: 0, label: "Same as no change" }} minimumPad={0.5} axisFormat={value => `${value < 0 ? "\u2212" : ""}${Math.abs(value)}%`}
        rows={LONG_RUN_TESTS.results.map(test => ({
          id: `${test.model} ${test.period}`, name: test.name, small: test.period, marks: [{ tone: test.model, value: test.edge }], from: 0, cells: [signedPercent(test.edge), `${test.luck}%`]
        }))}
        note="Edge is how much smaller the average error is than no change's. Luck is the chance of an edge this good by luck alone, as a rough number." />
    </section>
  );
}

function EnsembleTrial({ scored }: { scored: number }) {
  const done = scored >= TAKEOVER_DAYS;
  return (
    <section className="block">
      <h2>Ensemble trial</h2>
      <p className="note">
        {scored} of {TAKEOVER_DAYS} scored days. {done ? "The trial is long enough to compare it with LightGBM." : `The ensemble may replace LightGBM only after ${TAKEOVER_DAYS}, and only with the smaller error.`}
      </p>
      <Scale label="Scored days of the ensemble's trial" headings={["Model", "Days", "Left"]} domain={{ low: 0, high: Math.max(TAKEOVER_DAYS, scored) * 1.02 }}
        reference={{ value: TAKEOVER_DAYS, label: `${TAKEOVER_DAYS} needed` }}
        rows={[{ id: "ensemble", name: "Ensemble", small: "On trial", marks: [{ tone: "ensemble", value: scored }], from: 0, cells: [String(scored), String(Math.max(0, TAKEOVER_DAYS - scored))] }]} />
    </section>
  );
}
