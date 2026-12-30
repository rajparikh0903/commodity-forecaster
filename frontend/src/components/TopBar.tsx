import { Link, NavLink, useLocation } from "react-router";
import { useForecastData, useMonitoring } from "../api/queries.ts";
import { addDays, newYorkToday, previousSession, sessionsBetween } from "../domain/calendar.ts";
import { count, shortDate } from "../domain/format.ts";
import type { ReactNode } from "react";
import { Button } from "./Button.tsx";

const SCREENS = [
  { path: "/forecasts", label: "Forecasts" },
  { path: "/track-record", label: "Track record" },
  { path: "/monitoring", label: "Monitoring" }
];

function behind(sessions: number) {
  return sessions > 0 ? `, ${count(sessions, "session")} behind` : "";
}

function ForecastState() {
  const { data, kind, reason, retry } = useForecastData();
  const age = behind(sessionsBetween(data.lastClose, previousSession(newYorkToday())));
  return (
    <div className="data-state">
      <span role="status" title={reason || undefined}>
        {kind === "checking" && <><strong>Checking</strong> for live data</>}
        {kind === "live" && <><strong>Live</strong>, data to {shortDate(data.lastClose)}{age}</>}
        {kind === "saved" && <><strong>Live data unavailable</strong>, showing a saved copy to {shortDate(data.lastClose)}{age}<span className="reason">{reason}</span></>}
      </span>
      {kind === "saved" && <Button onClick={retry}>Try again</Button>}
    </div>
  );
}

function MonitoringState() {
  const { data, isFetching } = useMonitoring();
  const last = data?.checks.at(-1)?.checkedOn;
  // A check early on one day covers the sessions before it.
  const age = last ? behind(sessionsBetween(addDays(last, -1), previousSession(newYorkToday()))) : "";
  return (
    <div className="data-state">
      <span role="status">
        {data ? <><strong>Live</strong>{last ? `, checked on ${shortDate(last)}${age}` : ", no checks yet"}</>
          : isFetching ? <><strong>Checking</strong> for live data</> : <strong>Monitoring results unavailable</strong>}
      </span>
    </div>
  );
}

export function TopBar({ children }: { children?: ReactNode }) {
  const { pathname } = useLocation();
  return (
    <header className="top-bar">
      <div>
        <Link className="wordmark" to="/forecasts">Commodity Forecaster</Link>
        <nav className="screens" aria-label="Screens">
          {SCREENS.map(screen => <NavLink key={screen.path} to={screen.path}>{screen.label}</NavLink>)}
        </nav>
        {pathname.startsWith("/monitoring") ? <MonitoringState /> : <ForecastState />}
        {children}
      </div>
    </header>
  );
}
