import { QueryClient, useQuery } from "@tanstack/react-query";
import { useMemo } from "react";
import { SAVED_HISTORY } from "../data/savedHistory.ts";
import { buildDataset, type Dataset } from "../domain/dataset.ts";
import { fetchNewestRange, withRange } from "./forecast.ts";
import { fetchHistory } from "./history.ts";
import { fetchMonitoring } from "./monitoring.ts";

export const createQueryClient = () => new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 60 * 60 * 1000,    // the API looks for newer data once an hour
      gcTime: Infinity,
      retry: false,                 // the time limit is long already, and there is a Try again button
      networkMode: "always"         // when offline, fail and say so instead of waiting
    }
  }
});

export type DataKind = "checking" | "live" | "saved";
export interface ForecastData { data: Dataset; kind: DataKind; reason: string; retry: () => void }

const saved = buildDataset(SAVED_HISTORY);

/** Live forecasts, or the saved copy until they arrive. Never a mix of the two. */
export function useForecastData(): ForecastData {
  const history = useQuery({ queryKey: ["history"], queryFn: ({ signal }) => fetchHistory(SAVED_HISTORY, signal) });
  const newest = useQuery({ queryKey: ["forecast"], queryFn: ({ signal }) => fetchNewestRange(signal) });
  const data = useMemo(() => (history.data ? buildDataset(withRange(history.data, newest.data)) : saved), [history.data, newest.data]);
  return {
    data,
    kind: history.data ? "live" : history.isFetching ? "checking" : "saved",
    reason: history.error?.message ?? "",
    retry: () => { void history.refetch(); void newest.refetch(); }
  };
}

export const useMonitoring = () => useQuery({ queryKey: ["monitoring"], queryFn: ({ signal }) => fetchMonitoring(signal) });
