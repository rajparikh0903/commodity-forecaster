import { cleanup } from "@testing-library/react";
import { afterEach, beforeEach, vi } from "vitest";

// Every test runs on 30 December 2026, or "Due today" would break them tomorrow.
export const NOW = new Date("2026-12-30T15:00:00Z");
beforeEach(() => { vi.useFakeTimers({ now: NOW, toFake: ["Date"] }); });
afterEach(() => { cleanup(); vi.useRealTimers(); vi.unstubAllGlobals(); });

// jsdom draws nothing, so these pretend the page is 800 pixels wide.
globalThis.ResizeObserver = class {
  private readonly notify: ResizeObserverCallback;
  constructor(notify: ResizeObserverCallback) { this.notify = notify; }
  observe() { this.notify([{ contentRect: { width: 800 } } as ResizeObserverEntry], this); }
  unobserve() { /* nothing is watched */ }
  disconnect() { /* nothing is watched */ }
};
window.matchMedia = query => ({
  matches: query === "(hover: hover)", media: query, onchange: null,
  addEventListener: () => undefined, removeEventListener: () => undefined, addListener: () => undefined, removeListener: () => undefined, dispatchEvent: () => false
});
window.scrollTo = () => undefined;
