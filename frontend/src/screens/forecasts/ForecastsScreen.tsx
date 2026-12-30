import { useForecastData } from "../../api/queries.ts";
import { Button } from "../../components/Button.tsx";
import { useTitle } from "../../components/hooks.ts";
import { Ledger, type LedgerEntry } from "../../components/Ledger.tsx";
import { Segments } from "../../components/Segments.tsx";
import { known, useAddress } from "../../components/view.ts";
import type { Forecast } from "../../domain/dataset.ts";
import { cents, dollars, longDate, monthName, price, rowDate, shortDate, signed } from "../../domain/format.ts";
import { ledgerSummary, openStatus, origin, verdict } from "../../domain/sentences.ts";
import { COMMODITY } from "../../domain/settings.ts";
import { PERIODS } from "../periods.ts";
import { ForecastChart } from "./ForecastChart.tsx";
import { ForecastScale } from "./ForecastScale.tsx";

const FILTERS = [{ id: "all", label: "All" }, { id: "open", label: "Open" }, { id: "settled", label: "Settled" }] as const;
type FilterId = (typeof FILTERS)[number]["id"];
const keep = (filter: FilterId) => (forecast: Forecast) => filter === "all" || forecast.settled === (filter === "settled");
const CLOSER = { lgbm: "LightGBM closer", naive: "No change closer", tie: "Same miss" };

export function ForecastsScreen() {
  const { data } = useForecastData();
  const { params, go, linkTo } = useAddress();
  const { forecasts } = data;
  const newest = forecasts.at(-1);
  const forecast = forecasts.find(item => item.madeOn === params.get("made")) ?? newest;
  if (!forecast || !newest) throw new Error("There are no forecasts to show.");
  const filter = known(FILTERS, params.get("show")), period = known(PERIODS, params.get("range"));
  useTitle(`${COMMODITY.name}, ${shortDate(forecast.due)}`);

  const entries = forecasts.filter(keep(filter)).reverse().map((item): LedgerEntry => ({
    id: item.madeOn, to: linkTo({ made: item.madeOn }), group: monthName(item.due), title: rowDate(item.due), figure: price(item.lgbm),
    note: item.misses.lgbm !== null ? `Off by ${dollars(item.misses.lgbm)}` : openStatus(item),
    side: item.closer ? CLOSER[item.closer] : signed(cents(item.lgbm - item.naive))
  }));
  const step = (by: number) => { const next = forecasts[forecast.index + by]; if (next) go({ made: next.madeOn }); };

  return (
    <main className="screen">
      <Ledger heading={`${COMMODITY.name} forecasts by due date`} filterLabel="Show forecasts" filters={FILTERS} filter={filter}
        onFilter={show => go({ made: forecast.madeOn, show: show === "all" ? null : show })}
        summary={ledgerSummary(data)} entries={entries} currentId={forecast.madeOn}
        emptyText={filter === "open" ? "No open forecasts. A new one is added after each trading day." : "No settled forecasts yet. Each result arrives five sessions after its forecast."}
        reset={{ label: "Show all forecasts", onClick: () => go({ show: null }) }} />
      <article className="sheet" id="sheet" tabIndex={-1} aria-labelledby="sheet-heading">
        <div className="sheet-head">
          <div>
            <h1 id="sheet-heading">{COMMODITY.name} on {longDate(forecast.due)}</h1>
            <p className="note">{origin(forecast, shortDate)}</p>
          </div>
          <div className="steps">
            <Button disabled={forecast.index === 0} onClick={() => step(-1)}>Earlier</Button>
            <Button disabled={forecast === newest} onClick={() => step(1)}>Later</Button>
            <Button disabled={forecast === newest} onClick={() => go({ made: newest.madeOn })}>Newest</Button>
          </div>
        </div>
        <p className="verdict" aria-live="polite">{verdict(forecast, data.averageMiss)}</p>
        <ForecastScale forecast={forecast} averageMiss={data.averageMiss} settledCount={data.settled.length} />
        <div className="chart-head">
          <h2>Daily close, {COMMODITY.unit}</h2>
          <Segments label="Chart period" options={PERIODS} value={period} onChange={range => go({ range: range === "1m" ? null : range })} />
        </div>
        <ForecastChart data={data} forecast={forecast} period={period} onOpen={made => go({ made })} />
      </article>
    </main>
  );
}
