import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";

export function useMediaQuery(query: string) {
  const subscribe = useCallback((notify: () => void) => {
    const list = matchMedia(query);
    list.addEventListener("change", notify);
    return () => list.removeEventListener("change", notify);
  }, [query]);
  return useSyncExternalStore(subscribe, () => matchMedia(query).matches);
}

export const useOneColumn = () => useMediaQuery("(max-width: 60rem)");

/** Width of an element in whole pixels, kept up to date. It is 0 until the first measurement. */
export function useWidth<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  const [width, setWidth] = useState(0);
  useEffect(() => {
    const node = ref.current;
    if (!node) return;
    const observer = new ResizeObserver(([entry]) => { if (entry) setWidth(Math.round(entry.contentRect.width)); });
    observer.observe(node);
    return () => observer.disconnect();
  }, []);
  return [ref, width] as const;
}

export function useTitle(title: string) {
  useEffect(() => { document.title = `${title} | Commodity Forecaster`; }, [title]);
}

/** Moves the reader to the opened item, for one-column screens where the list sits below it. */
export function showSheet() {
  setTimeout(() => {
    document.getElementById("sheet")?.focus({ preventScroll: true });
    window.scrollTo({ top: 0 });
  });
}
