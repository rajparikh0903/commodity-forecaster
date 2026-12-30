import { ApiError, getJson, isObject, postJson } from "./client.ts";

export interface Fact { label: string; value: string }
export interface Evidence { title: string; facts: Fact[]; link: string }
export interface Answer {
  status: "answered" | "not_understood" | "unavailable";
  source: "ai" | "fixed";
  opening: { lang: string; text: string } | null;   // one line in the visitor's language
  answer: string;
  note: string | null;                              // why the AI did not write it
  dataUntil: string | null;
  evidence: Evidence[];
}
export interface AssistantStatus { enabled: boolean; ai: boolean }
export interface Question { question: string; screen: { name: string; made_on?: string } | null; previous_question: string | null }

const isText = (value: unknown): value is string => typeof value === "string" && value.trim() !== "";
const isDay = (value: unknown): value is string => typeof value === "string" && /^\d{4}-\d\d-\d\d$/.test(value);
const unreadable = () => new ApiError("The assistant sent an answer that could not be read.");

export async function fetchStatus(signal?: AbortSignal): Promise<AssistantStatus> {
  const body = await getJson("/assistant/status", signal);
  if (!isObject(body)) throw unreadable();
  return { enabled: body.enabled === true, ai: body.ai === true };
}

const readEvidence = (value: unknown): Evidence[] => !Array.isArray(value) ? [] : value.flatMap((card: unknown) => {
  // Only addresses inside the dashboard: a link that leaves it would be a fault.
  if (!isObject(card) || !isText(card.title) || !isText(card.link) || !/^\/[a-z]/.test(card.link)) return [];
  const facts = Array.isArray(card.facts) ? card.facts.filter((fact: unknown): fact is Record<"label" | "value", string> => isObject(fact) && isText(fact.label) && isText(fact.value)) : [];
  return [{ title: card.title, link: card.link, facts: facts.map(({ label, value }) => ({ label, value })) }];
});

export function readAnswer(body: unknown): Answer {
  if (!isObject(body) || !isText(body.answer) || (body.status !== "answered" && body.status !== "not_understood" && body.status !== "unavailable")) throw unreadable();
  const { opening } = body;
  return {
    status: body.status, source: body.source === "ai" ? "ai" : "fixed", answer: body.answer,
    opening: isObject(opening) && isText(opening.lang) && isText(opening.text) ? { lang: opening.lang, text: opening.text } : null,
    note: isText(body.note) ? body.note : null, dataUntil: isDay(body.data_until) ? body.data_until : null, evidence: readEvidence(body.evidence)
  };
}

export const askQuestion = async (question: Question) => readAnswer(await postJson("/assistant/ask", question));
