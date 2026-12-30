import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { Link } from "react-router";
import { Button } from "./Button.tsx";
import { showSheet, useOneColumn } from "./hooks.ts";
import { Segments, type Option } from "./Segments.tsx";
import { StateMessage } from "./StateMessage.tsx";

const PHONE_ROWS = 8;

export interface LedgerEntry { id: string; to: string; group: string; title: string; figure: string; note: string; side: string }

interface Props<Filter extends string> {
  heading: string;
  filterLabel: string;
  filters: readonly Option<Filter>[];
  filter: Filter;
  onFilter: (filter: Filter) => void;
  summary: string;
  entries: LedgerEntry[];
  currentId: string | null;
  emptyText: string;
  /** Missing when there is nothing to go back to. */
  reset?: { label: string; onClick: () => void };
}

/** The list on the left: newest first, grouped, with one Tab stop. Up, Down, Home and End move inside it. */
export function Ledger<Filter extends string>({ heading, filterLabel, filters, filter, onFilter, summary, entries, currentId, emptyText, reset }: Props<Filter>) {
  const list = useRef<HTMLDivElement>(null);
  const oneColumn = useOneColumn();
  const [showAll, setShowAll] = useState(false);
  const [stop, setStop] = useState<{ id: string; while: string | null }>();
  const focusNext = useRef(false);

  const shown = oneColumn && !showAll ? entries.slice(0, PHONE_ROWS) : entries;
  const groups: { name: string; entries: LedgerEntry[] }[] = [];
  for (const entry of shown) {
    const last = groups.at(-1);
    if (last?.name === entry.group) last.entries.push(entry);
    else groups.push({ name: entry.group, entries: [entry] });
  }
  // The Tab stop is the row last reached with the arrow keys, until another item is opened.
  const candidates = [stop?.while === currentId ? stop?.id : undefined, currentId, shown[0]?.id];
  const tabStop = candidates.find(id => shown.some(entry => entry.id === id));

  useEffect(() => {
    const box = list.current;
    if (oneColumn || !box) return;
    keepInView(box, box.querySelector("[aria-current]"));
  }, [currentId, filter, oneColumn]);

  useEffect(() => {
    if (!showAll || !focusNext.current) return;
    focusNext.current = false;
    list.current?.querySelectorAll<HTMLElement>(".entry")[PHONE_ROWS]?.focus();
  }, [showAll]);

  function onKeyDown(event: KeyboardEvent) {
    const rows = [...(list.current?.querySelectorAll<HTMLElement>(".entry") ?? [])];
    const now = rows.indexOf(document.activeElement as HTMLElement);
    const to = { ArrowDown: now + 1, ArrowUp: now - 1, Home: 0, End: rows.length - 1 }[event.key];
    if (now < 0 || to === undefined) return;
    event.preventDefault();
    rows[to]?.focus();
  }

  return (
    <section className="ledger" aria-labelledby="ledger-heading">
      <div className="ledger-head">
        <h2 id="ledger-heading">{heading}</h2>
        <Segments label={filterLabel} options={filters} value={filter} onChange={id => { setShowAll(false); onFilter(id); }} />
        <p className="note">{summary}</p>
      </div>
      <div className="ledger-list" ref={list} onKeyDown={onKeyDown}>
        {groups.map(group => (
          <div key={group.name}>
            <h3>{group.name}</h3>
            <ol>
              {group.entries.map(entry => (
                <li key={entry.id}>
                  <Link className="entry" to={entry.to} aria-current={entry.id === currentId ? "true" : undefined} tabIndex={entry.id === tabStop ? 0 : -1}
                    onFocus={() => setStop({ id: entry.id, while: currentId })} onClick={() => { if (oneColumn) showSheet(); }}>
                    <span className="entry-date">{entry.title}</span><span className="figure">{entry.figure}</span>
                    <span className="note">{entry.note}</span><span className="note">{entry.side}</span>
                  </Link>
                </li>
              ))}
            </ol>
          </div>
        ))}
        {!entries.length && <StateMessage action={reset}>{emptyText}</StateMessage>}
        {shown.length < entries.length && (
          <div className="ledger-more"><Button onClick={() => { focusNext.current = true; setShowAll(true); }}>Show all {entries.length}</Button></div>
        )}
      </div>
    </section>
  );
}

/** Scrolls only the list, never the page. */
function keepInView(list: HTMLElement, row: Element | null) {
  if (!row) return;
  const box = list.getBoundingClientRect(), item = row.getBoundingClientRect();
  if (item.top < box.top + 48) list.scrollTop -= box.top + 48 - item.top;
  else if (item.bottom > box.bottom - 16) list.scrollTop += item.bottom - box.bottom + 16;
}
