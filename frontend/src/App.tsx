import { useEffect, type MouseEvent } from "react";
import { Link, Navigate, Route, Routes, useLocation, useNavigationType } from "react-router";
import { AskButton } from "./assistant/AskButton.tsx";
import { AskPanel } from "./assistant/AskPanel.tsx";
import { useAssistant } from "./assistant/useAssistant.ts";
import { ErrorBoundary } from "./components/ErrorBoundary.tsx";
import { useOneColumn, useTitle } from "./components/hooks.ts";
import { TopBar } from "./components/TopBar.tsx";
import { ForecastsScreen } from "./screens/forecasts/ForecastsScreen.tsx";
import { MonitoringScreen } from "./screens/monitoring/MonitoringScreen.tsx";
import { TrackRecordScreen } from "./screens/track-record/TrackRecordScreen.tsx";

const skipToSheet = (event: MouseEvent) => {
  event.preventDefault();   // keeps the address as it is
  document.getElementById("sheet")?.focus();
};

function NotFound() {
  useTitle("Page not found");
  return (
    <main className="message-screen" id="sheet" tabIndex={-1}>
      <h1>This page was not found</h1>
      <p>The address may be mistyped or out of date.</p>
      <p><Link to="/forecasts">Go to the forecasts</Link></p>
    </main>
  );
}

export function App() {
  const { pathname } = useLocation();
  const navigation = useNavigationType();
  const assistant = useAssistant();
  const fullScreen = useOneColumn();
  useEffect(() => { if (navigation === "PUSH") window.scrollTo(0, 0); }, [pathname]);   // eslint-disable-line react-hooks/exhaustive-deps -- only when the screen changes
  return (
    <ErrorBoundary>
      <div className={assistant.isOpen ? "page is-asking" : "page"} inert={assistant.isOpen && fullScreen}>
        <a className="skip-link" href="#sheet" onClick={skipToSheet}>{pathname === "/forecasts" ? "Skip to the open forecast" : "Skip to the results"}</a>
        <TopBar>{assistant.isAvailable && <AskButton isOpen={assistant.isOpen} onClick={assistant.isOpen ? assistant.close : assistant.open} />}</TopBar>
        <ErrorBoundary key={pathname}>
          <Routes>
            <Route path="/" element={<Navigate to="/forecasts" replace />} />
            <Route path="/forecasts" element={<ForecastsScreen />} />
            <Route path="/track-record" element={<TrackRecordScreen />} />
            <Route path="/monitoring" element={<MonitoringScreen />} />
            <Route path="*" element={<NotFound />} />
          </Routes>
        </ErrorBoundary>
      </div>
      {assistant.isOpen && <ErrorBoundary><AskPanel assistant={assistant} fullScreen={fullScreen} /></ErrorBoundary>}
    </ErrorBoundary>
  );
}
