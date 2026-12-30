import type { ReactNode } from "react";
import { Button } from "./Button.tsx";

interface Props { title?: string; children: ReactNode; action?: { label: string; onClick: () => void }; urgent?: boolean }

/** What a part of the page says when it is empty or could not load. */
export function StateMessage({ title, children, action, urgent = false }: Props) {
  return (
    <div className="empty" role={urgent ? "alert" : undefined}>
      {title && <h2>{title}</h2>}
      <p>{children}</p>
      {action && <Button onClick={action.onClick}>{action.label}</Button>}
    </div>
  );
}

/** Grey rows that hold the space while data is on its way. */
export function Placeholder({ rows, label }: { rows: number; label: string }) {
  return (
    <div className="placeholder" role="status">
      <span className="visually-hidden">{label}</span>
      {Array.from({ length: rows }, (_, index) => <span key={index} aria-hidden="true" />)}
    </div>
  );
}
