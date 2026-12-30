import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, type SubmitEvent } from "react";
import suggested from "../../../api/assistant/suggested.json";
import type { Answer } from "../api/assistant.ts";
import { useForecastData } from "../api/queries.ts";
import { Button } from "../components/Button.tsx";
import { newYorkToday, previousSession, sessionsBetween } from "../domain/calendar.ts";
import { fullDate } from "../domain/format.ts";
import { ASK_BUTTON_ID } from "./AskButton.tsx";
import { EvidenceCard } from "./EvidenceCard.tsx";
import type { Assistant, Exchange } from "./useAssistant.ts";

const LONGEST_QUESTION = 300;
const ISSUES = "https://github.com/rajparikh0903/commodity-forecaster/issues/new";
// Every suggested question except the one about the open forecast, which makes sense only beside it.
const EVERYTHING = Object.values(suggested).flat().filter(question => !question.includes("this forecast"));

/** A pre-filled GitHub issue. The visitor reads it there first, and nothing is sent from here. */
const reportLink = ({ question }: Exchange, answer: Answer) => `${ISSUES}?${new URLSearchParams({
  title: "Wrong answer from the assistant",
  body: `Question: ${question}\n\nAnswer: ${answer.answer}\n\nData to: ${answer.dataUntil ?? "not given"}\n\nWhat is wrong with it?\n`
})}`;

function Questions({ list, ask, disabled }: { list: string[]; ask: (question: string) => void; disabled: boolean }) {
  return <ul className="questions">{list.map(question => <li key={question}><Button disabled={disabled} onClick={() => ask(question)}>{question}</Button></li>)}</ul>;
}

function DataDate({ until }: { until: string }) {
  const { data, retry } = useForecastData();
  const queries = useQueryClient();
  const isOld = sessionsBetween(until, previousSession(newYorkToday())) > 0;
  const reload = () => { retry(); void queries.invalidateQueries({ queryKey: ["monitoring"] }); };
  return (
    <>
      <p className="note">Data to {fullDate(until)}{isOld && ", out of date"}.</p>
      {until !== data.lastClose && (
        <div className="other-day">
          <p className="note">The page shows data until {fullDate(data.lastClose)}. This answer uses {fullDate(until)}.</p>
          <Button onClick={reload}>Reload the page's data</Button>
        </div>
      )}
    </>
  );
}

function AnswerView({ exchange, answer, assistant, onFollow }: { exchange: Exchange; answer: Answer; assistant: Assistant; onFollow: () => void }) {
  return (
    <>
      {answer.source === "ai" && <p className="note"><span className="ai-label">AI</span> Written by AI, with figures from the database.</p>}
      {answer.opening && <p className="note" lang={answer.opening.lang}>{answer.opening.text}</p>}
      <p className="answer">{answer.answer}</p>
      {answer.note && <p className="note">{answer.note}</p>}
      {answer.status === "not_understood" && <Questions list={EVERYTHING} ask={assistant.ask} disabled={assistant.isWaiting} />}
      {answer.evidence.map(evidence => <EvidenceCard key={evidence.title} evidence={evidence} onFollow={onFollow} />)}
      {answer.dataUntil && <DataDate until={answer.dataUntil} />}
      {answer.status === "answered" && <p className="note"><a href={reportLink(exchange, answer)} target="_blank" rel="noopener noreferrer">Report a wrong answer</a></p>}
    </>
  );
}

/** Beside the page on a computer, and over the whole screen on a phone. */
export function AskPanel({ assistant, fullScreen }: { assistant: Assistant; fullScreen: boolean }) {
  const { exchanges, close, ask, retry, isWaiting, isAwake, usesAi, screenName } = assistant;
  const panel = useRef<HTMLElement>(null), heading = useRef<HTMLHeadingElement>(null), box = useRef<HTMLInputElement>(null);
  const newest = exchanges[0];
  const waitingText = isAwake ? "Looking up the figures" : "Waking the server, this can take a minute";

  // On a phone the keyboard would cover the suggestions, so the reader starts at the heading there.
  useEffect(() => { (fullScreen ? heading : box).current?.focus(); }, [fullScreen]);
  useEffect(() => () => { setTimeout(() => document.getElementById(ASK_BUTTON_ID)?.focus()); }, []);
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => { if (event.key === "Escape") close(); };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [close]);
  useEffect(() => { panel.current?.scrollTo({ top: 0 }); }, [newest?.id]);   // a new answer starts at the top

  const submit = (event: SubmitEvent<HTMLFormElement>) => {
    event.preventDefault();
    const input = box.current;
    if (!input?.value.trim() || isWaiting) return;
    ask(input.value);
    input.value = "";
  };

  return (
    <section className="ask-panel" id="ask-panel" ref={panel} role={fullScreen ? "dialog" : "complementary"} aria-modal={fullScreen || undefined} aria-labelledby="ask-heading">
      <div className="ask-head">
        <h2 id="ask-heading" ref={heading} tabIndex={-1}>Ask about the forecasts</h2>
        <Button onClick={close}>Close</Button>
      </div>
      <form onSubmit={submit}>
        <label htmlFor="ask-box" className="visually-hidden">Your question</label>
        <input id="ask-box" ref={box} type="text" maxLength={LONGEST_QUESTION} autoComplete="off" enterKeyHint="send" placeholder="Type a question" />
        <Button type="submit" disabled={isWaiting}>Send</Button>
      </form>
      <p className="note">
        It knows the forecasts, the track record, the daily checks and past gold prices. It does not give investment advice.
        {usesAi && " Typed questions go to an outside AI service, so please leave out personal details."}
      </p>
      <p className="visually-hidden" role="status">{newest ? newest.answer?.answer ?? newest.problem ?? waitingText : ""}</p>
      <ol className="exchanges" aria-label="Answers, newest first">
        {exchanges.map(exchange => (
          <li key={exchange.id}>
            <h3>{exchange.question}</h3>
            {exchange.answer ? <AnswerView exchange={exchange} answer={exchange.answer} assistant={assistant} onFollow={() => { if (fullScreen) close(); }} />
              : exchange.problem ? <div className="other-day"><p>There is no answer. {exchange.problem}</p><Button disabled={isWaiting} onClick={() => retry(exchange)}>Try again</Button></div>
                : <p className="note" aria-hidden="true">{waitingText}</p>}
          </li>
        ))}
      </ol>
      <h3>{exchanges.length ? "More questions" : "Try one of these"}</h3>
      <Questions list={suggested[screenName as keyof typeof suggested]} ask={ask} disabled={isWaiting} />
    </section>
  );
}
