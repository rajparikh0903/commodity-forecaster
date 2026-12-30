import { Link } from "react-router";
import type { Evidence } from "../api/assistant.ts";

const PAGES = [["/forecasts", "Open in Forecasts"], ["/track-record", "Open in Track record"], ["/monitoring", "Open in Monitoring"]] as const;

/** The figures behind an answer. They come from the database, never from the AI's text. */
export function EvidenceCard({ evidence: { title, facts, link }, onFollow }: { evidence: Evidence; onFollow: () => void }) {
  return (
    <div className="evidence">
      <h3>{title}</h3>
      {facts.length > 0 && <dl>{facts.map(({ label, value }) => <div key={label}><dt>{label}</dt><dd className="figure">{value}</dd></div>)}</dl>}
      <Link to={link} onClick={onFollow}>{PAGES.find(([path]) => link.startsWith(path))?.[1] ?? "Open"}</Link>
    </div>
  );
}
