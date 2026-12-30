import { useQuery } from "@tanstack/react-query";
import { useCallback, useRef, useState } from "react";
import { useLocation, useSearchParams } from "react-router";
import { askQuestion, fetchStatus, type Answer } from "../api/assistant.ts";
import { useForecastData } from "../api/queries.ts";

export interface Exchange { id: number; question: string; previous: string | null; answer: Answer | null; problem: string | null }

/** Which screen, and on Forecasts which forecast, is open. This is what "this one" means. */
function useOpenScreen() {
  const { pathname } = useLocation();
  const [params] = useSearchParams();
  const { data } = useForecastData();
  const name = pathname.split("/")[1] ?? "";
  if (name === "forecasts") return { name, made_on: data.forecasts.find(item => item.madeOn === params.get("made"))?.madeOn ?? data.lastClose };
  return name === "track-record" || name === "monitoring" ? { name } : null;
}

/** The conversation. It lives above the screens, so it stays while moving between them, and is gone when the page closes. */
export function useAssistant() {
  const [isOpen, setOpen] = useState(false);
  const [exchanges, setExchanges] = useState<Exchange[]>([]);   // newest first
  const nextId = useRef(1);
  const screen = useOpenScreen();
  const status = useQuery({ queryKey: ["assistant"], queryFn: ({ signal }) => fetchStatus(signal) });
  const isWaiting = exchanges.some(exchange => !exchange.answer && !exchange.problem);

  const send = async (exchange: Exchange) => {
    const done = (change: Partial<Exchange>) => setExchanges(list => list.map(item => (item.id === exchange.id ? { ...item, ...change } : item)));
    done({ problem: null });
    try {
      done({ answer: await askQuestion({ question: exchange.question, screen, previous_question: exchange.previous }) });
    } catch (error) {
      done({ problem: error instanceof Error ? error.message : "The assistant did not answer." });
    }
  };
  const ask = (text: string) => {
    const question = text.trim();
    if (!question || isWaiting) return;
    const previous = exchanges.find(item => item.answer?.status === "answered")?.question ?? null;
    const exchange = { id: nextId.current++, question, previous, answer: null, problem: null };
    setExchanges(list => [exchange, ...list]);
    void send(exchange);
  };

  return {
    // Shown while the server is still waking up. Hidden when the assistant is off, or the API has none or cannot be reached.
    isAvailable: status.data?.enabled ?? status.isFetching,
    usesAi: status.data?.ai ?? false, isAwake: status.isSuccess,
    isOpen, exchanges, isWaiting, screenName: screen?.name ?? "forecasts",
    open: useCallback(() => setOpen(true), []), close: useCallback(() => setOpen(false), []), ask, retry: (exchange: Exchange) => void send(exchange)
  };
}
export type Assistant = ReturnType<typeof useAssistant>;
