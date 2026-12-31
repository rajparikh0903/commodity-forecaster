import { useForecastData, useMonitoring } from "../../api/queries.ts";
import { Button } from "../../components/Button.tsx";
import { useTitle } from "../../components/hooks.ts";
import { Ledger, type LedgerEntry } from "../../components/Ledger.tsx";
import { Scale } from "../../components/Scale.tsx";
import { Segments } from "../../components/Segments.tsx";
import { Placeholder, StateMessage } from "../../components/StateMessage.tsx";
import { known, useAddress } from "../../components/view.ts";
import { sessionsBetween } from "../../domain/calendar.ts";
import { count, fullDate, longDate, monthName, percent, rowDate, short, shortDate, signed, whole } from "../../domain/format.ts";
import { RESULT_LABEL, resultOf, type Check, type MonitoringData } from "../../domain/monitoring.ts";
import { driftSentence, errorSentence, monitoringHeading, rangeSentence, retrainSentence } from "../../domain/sentences.ts";
import { DRIFT_LIMIT, ERROR_LIMIT, RANGE_LEVEL, RETRAIN_WAIT, ROLLING_WINDOW } from "../../domain/settings.ts";
import { PERIODS } from "../periods.ts";
import { RollingErrorChart } from "./RollingErrorChart.tsx";

const FILTERS = [{ id: "all", label: "All" }, { id: "alarms", label: "Alarms" }, { id: "clear", label: "No alarm" }] as const;

export function MonitoringScreen() {
  const monitoring = useMonitoring();
  useTitle("Monitoring");
  if (monitoring.data) return <Results monitoring={monitoring.data} />;
  if (monitoring.isFetching) return <Loading />;
  return (
    <main className="screen is-single">
      <article className="sheet" id="sheet" tabIndex={-1} aria-labelledby="sheet-heading">
        <h1 id="sheet-heading">Monitoring results could not be loaded</h1>
        <StateMessage urgent action={{ label: "Try again", onClick: () => void monitoring.refetch() }}>
          {monitoring.error?.message ?? "The API did not answer."} The other screens still work.
        </StateMessage>
      </article>
    </main>
  );
}

function Loading() {
  return (
    <main className="screen">
      <section className="ledger" aria-hidden="true"><div className="ledger-head"><h2>Daily checks</h2></div><div className="ledger-list"><Placeholder rows={8} label="" /></div></section>
      <article className="sheet" id="sheet" tabIndex={-1} aria-labelledby="sheet-heading">
        <h1 id="sheet-heading">Loading the daily checks</h1>
        <p className="note">The free server can take over a minute to wake up.</p>
        <Placeholder rows={5} label="Loading monitoring results" />
      </article>
    </main>
  );
}

function Results({ monitoring }: { monitoring: MonitoringData }) {
  const { params, go, linkTo } = useAddress();
  const { checks } = monitoring;
  const filter = known(FILTERS, params.get("show"));
  const newest = checks.at(-1);
  const check = checks.find(item => item.checkedOn === params.get("day")) ?? newest;
  const position = check ? checks.indexOf(check) : -1;
  const alarms = checks.filter(item => resultOf(item) !== "none").length;

  const entries = checks.filter(item => filter === "all" || (resultOf(item) !== "none") === (filter === "alarms")).reverse().map((item): LedgerEntry => ({
    id: item.checkedOn, to: linkTo({ day: item.checkedOn }), group: monthName(item.checkedOn), title: rowDate(item.checkedOn),
    figure: item.lgbm === null ? "\u2013" : percent(item.lgbm), note: RESULT_LABEL[resultOf(item)], side: item.drift === null ? "Drift not checked" : `${whole(item.drift)}% drifted`
  }));
  const step = (by: number) => { const next = checks[position + by]; if (next) go({ day: next.checkedOn }); };

  return (
    <main className="screen">
      <Ledger heading="Daily checks" filterLabel="Show checks" filters={FILTERS} filter={filter} onFilter={show => go({ show: show === "all" ? null : show })}
        summary={checks.length ? `${count(alarms, "alarm day")} in ${count(checks.length, "check")}. The figure is LightGBM's error.` : "No checks yet."}
        entries={entries} currentId={check?.checkedOn ?? null}
        emptyText={!checks.length ? "The first daily check will appear here after the next daily run." : filter === "alarms" ? "No alarms so far." : "Every check so far raised an alarm."}
        reset={checks.length ? { label: "Show all checks", onClick: () => go({ show: null }) } : undefined} />
      <article className="sheet" id="sheet" tabIndex={-1} aria-labelledby="sheet-heading">
        {check ? (
          <>
            <div className="sheet-head">
              <div>
                <h1 id="sheet-heading">{monitoringHeading(check)}</h1>
                <p className="note">Checked on {longDate(check.checkedOn)}. {RESULT_LABEL[resultOf(check)]}.</p>
              </div>
              <div className="steps">
                <Button disabled={position === 0} onClick={() => step(-1)}>Earlier</Button>
                <Button disabled={check === newest} onClick={() => step(1)}>Later</Button>
                <Button disabled={check === newest} onClick={() => go({ day: newest?.checkedOn ?? null })}>Newest</Button>
              </div>
            </div>
            <ErrorCheck check={check} />
            <DriftCheck check={check} />
          </>
        ) : (
          <>
            <h1 id="sheet-heading">No checks yet</h1>
            <StateMessage>The error and drift checks will appear here after the next daily run.</StateMessage>
          </>
        )}
        <RollingError checkedOn={check?.checkedOn ?? null} />
        <Retraining lastRetrain={monitoring.lastRetrain} earlier={monitoring.earlierRetrain} />
        <RangeCheck range={monitoring.range} />
      </article>
    </main>
  );
}

function ErrorCheck({ check }: { check: Check }) {
  const row = (tone: "lgbm" | "naive", name: string, small: string) => {
    const value = check[tone];
    return value === null ? [] : [{ id: tone, name, small, marks: [{ tone, value }], from: 0, cells: [percent(value), signed(value - ERROR_LIMIT)] as [string, string] }];
  };
  const rows = [...row("lgbm", "LightGBM", "Main model"), ...row("naive", "No change", "The baseline to beat")];
  return (
    <section className="block">
      <h2>Error check</h2>
      <p className="note" aria-live="polite">{errorSentence(check)}</p>
      {rows.length > 0 && check.lgbm !== null && (
        <Scale label={`Average error over the last ${ROLLING_WINDOW} results, in percent`} headings={["Model", "Error", "To limit"]} rows={rows}
          domain={{ low: 0, high: Math.max(ERROR_LIMIT, check.lgbm, check.naive ?? 0) * 1.15 }} axisFormat={value => `${value}%`}
          reference={{ value: ERROR_LIMIT, label: `Limit ${ERROR_LIMIT}%` }} />
      )}
    </section>
  );
}

function DriftCheck({ check }: { check: Check }) {
  return (
    <section className="block">
      <h2>Drift check</h2>
      <p className="note" aria-live="polite">{driftSentence(check)}</p>
      {check.drift !== null && (
        <Scale label="Share of inputs that drifted, in percent" headings={["Inputs", "Drifted", "To limit"]} domain={{ low: 0, high: 104 }} axisFormat={value => `${value}%`}
          reference={{ value: DRIFT_LIMIT, label: `Limit ${DRIFT_LIMIT}%` }}
          rows={[{ id: "drift", name: "Checked inputs", small: "Last 30 days", marks: [{ tone: "lgbm", value: check.drift }], from: 0, cells: [`${whole(check.drift)}%`, `${check.drift >= DRIFT_LIMIT ? "+" : "\u2212"}${whole(Math.abs(check.drift - DRIFT_LIMIT))}`] }]} />
      )}
    </section>
  );
}

function RollingError({ checkedOn }: { checkedOn: string | null }) {
  const { data, kind } = useForecastData();
  const { params, go } = useAddress();
  const period = known(PERIODS, params.get("range"));
  return (
    <section>
      <div className="chart-head">
        <h2>Error over the last {ROLLING_WINDOW} results, over time</h2>
        <Segments label="Chart period" options={PERIODS} value={period} onChange={range => go({ range: range === "1m" ? null : range })} />
      </div>
      {kind !== "live" && <p className="note">From the saved copy, with results to {shortDate(data.lastClose)}.</p>}
      <RollingErrorChart data={data} period={period} checkedOn={checkedOn} />
    </section>
  );
}

function Retraining({ lastRetrain, earlier }: { lastRetrain: string | null; earlier: string | null }) {
  const { data } = useForecastData();
  const since = lastRetrain === null ? 0 : sessionsBetween(lastRetrain, data.lastClose);
  const passed = Math.min(since, RETRAIN_WAIT);
  return (
    <section className="block">
      <h2>Retraining</h2>
      <p className="note">{retrainSentence(lastRetrain, since, fullDate, earlier)}</p>
      {lastRetrain !== null && (
        <Scale label="Trading days since the last retrain" headings={["Since", "Passed", "Left"]} domain={{ low: 0, high: RETRAIN_WAIT * 1.04 }}
          reference={{ value: RETRAIN_WAIT, label: `${RETRAIN_WAIT} days` }}
          rows={[{ id: "wait", name: shortDate(lastRetrain), small: "Last retrain", marks: [{ tone: "lgbm", value: passed }], from: 0, cells: [String(passed), String(RETRAIN_WAIT - passed)] }]} />
      )}
    </section>
  );
}

function RangeCheck({ range }: { range: MonitoringData["range"] }) {
  const share = range.scored ? (range.inside / range.scored) * 100 : null;
  return (
    <section className="block">
      <h2>Price range check</h2>
      <p className="note">{rangeSentence(range, RANGE_LEVEL)}</p>
      {share !== null && (
        <Scale label="How often the real price was inside the ensemble's range, in percent" headings={["Model", "Inside", "Share"]} domain={{ low: 0, high: 104 }} axisFormat={value => `${value}%`}
          reference={{ value: RANGE_LEVEL, label: `Aim ${RANGE_LEVEL}%` }}
          rows={[{ id: "range", name: "Ensemble", small: `${RANGE_LEVEL}% range`, marks: [{ tone: "ensemble", value: share }], from: 0, cells: [`${range.inside}/${range.scored}`, `${short(share)}%`] }]} />
      )}
    </section>
  );
}
