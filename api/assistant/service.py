"""Puts an answer together: choose a lookup, run it, write a sentence, add the evidence."""
import time
from datetime import datetime
from typing import NamedTuple
from zoneinfo import ZoneInfo

from api.assistant import ai, language, simple, slots
from api.assistant.limits import limits
from api.assistant.lookups import LOOKUPS, BadInput, NoData

TIME_LIMIT = 15           # seconds, then the version without AI answers
NOTES = {"resting": "Simple answer: the AI is resting until tomorrow.", "busy": "Simple answer: the AI is busy right now.",
         "unavailable": "Simple answer: the AI is not available.", "refused": "Simple answer: the AI's wording did not pass the check."}
SUGGESTED = {language.clean(question) for questions in simple.SUGGESTED.values() for question in questions}
MARKET_TIME = ZoneInfo("America/New_York")


class Answer(NamedTuple):
    body: dict                   # what the page receives
    topic: str                   # for the log
    reply: str | None = None     # the key of the fixed reply, if that is what was sent
    lookups: tuple = ()          # the lookups that were used
    tokens: int = 0
    check: str | None = None     # why the AI's answer was not used, for the log


def market_day():
    """Today in New York, as on the dashboard."""
    return datetime.now(MARKET_TIME).date()


def run(calls):
    """The results of up to two lookups. A second one without data is left out."""
    results = []
    for name, inputs in calls[:2]:
        try:
            results.append(LOOKUPS[name](**inputs))
        except NoData:
            if not results:
                raise
    return results


def data_day(results):
    days = [r["data_until"] for r in results if r.get("data_until")]
    return str(days[0]) if days else None


def body(text, spoken, status="answered", source="fixed", data_until=None, evidence=()):
    return {"status": status, "source": source, "opening": language.LINES.get(spoken), "answer": text,
            "note": None, "data_until": data_until, "evidence": list(evidence)}


def fixed_reply(reply, spoken, topic):
    text, link = simple.REPLIES[reply]
    cards = [{"title": "Where to look", "facts": [], "link": link}] if link else []
    status = "not_understood" if reply == "not_understood" else "answered"
    return Answer(body(text, spoken, status=status, evidence=cards), topic, reply=reply)


def answer_simply(question, screen=None, previous=None, today=None):
    """An answer without AI."""
    spoken, plan = simple.plan(question, screen, previous, today or market_day())
    if plan.reply:
        return fixed_reply(plan.reply, spoken, plan.topic)
    used = tuple(name for name, _ in plan.calls)
    try:
        results = run(plan.calls)
    except NoData as nothing:
        return Answer(body(str(nothing), spoken), plan.topic, lookups=used)
    filled, cards = slots.prepare(results)
    text = slots.fill(simple.sentences(plan.intent, results, filled), filled)
    return Answer(body(text, spoken, data_until=data_day(results), evidence=cards), plan.topic, lookups=used)


TOPICS = {"get_forecast": "forecast", "find_forecasts": "forecast", "get_track_record": "accuracy", "get_monitoring": "monitoring",
          "get_price_history": "price_history", "get_project_facts": "how_it_works"}


def answer_with_ai(question, screen=None, previous=None, today=None):
    """The AI picks the lookups and writes the sentence. When anything goes wrong, the version without AI answers."""
    today = today or market_day()
    talk, spoken = ai.Conversation(time.monotonic() + TIME_LIMIT), language.read(question)[0]
    try:
        reply, calls = talk.choose(question, screen, previous, today)
        if reply:          # the writing model never sees these questions
            topic = "cannot_know" if reply in simple.CANNOT_KNOW else reply
            return fixed_reply(reply, spoken, topic)._replace(tokens=talk.tokens)
        used, topic = tuple(name for name, _ in calls), TOPICS[calls[0][0]]
        try:
            results = run(calls)
        except NoData as nothing:
            return Answer(body(str(nothing), spoken), topic, lookups=used, tokens=talk.tokens)
        filled, cards = slots.prepare(results)
        text = slots.fill(talk.write(question, filled), filled)
        return Answer(body(text, spoken, source="ai", data_until=data_day(results), evidence=cards), topic, lookups=used, tokens=talk.tokens)
    except BadInput:
        why, note = "bad input", "unavailable"
    except slots.Rejected as fault:
        why, note = str(fault), "refused"
    except ai.Unavailable as fault:
        why, note = fault.reason, "resting" if fault.wait > 3600 else "unavailable"
        if fault.wait:
            limits.pause(fault.wait)
    simple_answer = answer_simply(question, screen, previous, today)
    return with_note(simple_answer, note)._replace(tokens=talk.tokens, check=why)


def with_note(answer, note):
    return answer._replace(body={**answer.body, "note": NOTES[note]})


def answer(question, screen=None, previous=None, who=None):
    """With AI when it is there and within its limits. Suggested questions never use it."""
    if not ai.available() or language.clean(question) in SUGGESTED:
        return answer_simply(question, screen, previous)
    refused = limits.refuse_ai(who)
    if refused:
        return with_note(answer_simply(question, screen, previous), refused)
    return answer_with_ai(question, screen, previous)
