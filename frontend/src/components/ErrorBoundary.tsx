import { Component, type ReactNode } from "react";
import { Button } from "./Button.tsx";

/** Shows a message instead of a blank page when a screen crashes. */
export class ErrorBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  override state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  override render() {
    if (!this.state.failed) return this.props.children;
    return (
      <main className="message-screen" id="sheet" tabIndex={-1} role="alert">
        <h1>Something went wrong on this page</h1>
        <p>The page could not be drawn. Loading it again usually helps.</p>
        <Button onClick={() => window.location.reload()}>Reload the page</Button>
      </main>
    );
  }
}
