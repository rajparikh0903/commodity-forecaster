"""Puts an answer together: choose a lookup, run it, write a sentence, add the evidence."""
from datetime import datetime
from typing import NamedTuple
from zoneinfo import ZoneInfo

from api.assistant import language, simple, slots
from api.assistant.lookups import LOOKUPS, NoData

MARKET_TIME = ZoneInfo("America/New_York")


class Answer(NamedTuple):
    body: dict                   # what the page receives
    topic: str                   # for the log
    reply: str | None = None     # the key of the fixed reply, if that is what was sent
    lookups: tuple = ()          # the lookups that were used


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
