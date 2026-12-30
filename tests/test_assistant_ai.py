"""The assistant with a FAKE AI. Groq's real client talks to a pretend server, so nothing leaves this machine."""
import json
import logging
import re
from datetime import date

import groq
import httpx
import pytest
from fastapi.testclient import TestClient

import made_up_db
from api.assistant import ai, limits as limits_file, lookups, routes, service, simple, slots
from api.assistant.limits import Limits, limits
from api.main import app
from evaluation.assistant import marking

client = TestClient(app)
KEY = "test-key-that-must-stay-secret"
GOOD = "It is ahead lately, but {luck_verdict}: {lgbm_average_miss}, against {no_change_average_miss}. {long_run_result}."


def lookup(name, **inputs):
    empty = dict.fromkeys(["date", "start", "end", "show", "kind", "model", "limit", "topic"])
    return {"name": name, **empty, **inputs}


def choice(*chosen, reply="lookup"):
    return {"reply": reply, "lookups": list(chosen)}


class FakeGroq:
    """Answers the choosing model with `choose` and the writing model with each of `write` in turn."""

    def __init__(self):
        self.choose, self.write, self.requests = choice(lookup("get_track_record", show="all")), [{"answer": GOOD}], []

    def __call__(self, request):
        sent = json.loads(request.content)
        self.requests.append(sent)
        chooser = sent["model"] == ai.CHOOSER
        reply = self.choose if chooser else self.write[min(self.count(ai.WRITER), len(self.write)) - 1]
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, httpx.Response):
            return reply
        content = reply if isinstance(reply, str) else json.dumps(reply)
        return httpx.Response(200, json={
            "id": "x", "object": "chat.completion", "created": 1, "model": sent["model"],
            "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": content}}],
            "usage": {"prompt_tokens": 90, "completion_tokens": 10, "total_tokens": 100}})

    def count(self, model=None):
        return sum(model is None or sent["model"] == model for sent in self.requests)


@pytest.fixture
def fake(tmp_path, monkeypatch):
    monkeypatch.setenv("COMMODITY_DB", made_up_db.make(tmp_path / "test.duckdb"))
    monkeypatch.setenv("GROQ_API_KEY", KEY)
    monkeypatch.setattr(service, "market_day", lambda: date(2027, 1, 2))
    server = FakeGroq()
    made = groq.Groq(api_key=KEY, max_retries=0, http_client=httpx.Client(transport=httpx.MockTransport(server)))
    monkeypatch.setattr(ai, "client", lambda key: made)
    limits.reset()
    return server


def ask(question="Tell me how well it does", **more):
    got = client.post("/assistant/ask", json={"question": question, **more})
    assert got.status_code == 200
    return got.json()


def fell_back(got, note):
    """The visitor still got a useful answer, without AI, and knows why."""
    return got["source"] == "fixed" and got["note"] == service.NOTES[note] and got["answer"] and got["status"] in ("answered", "not_understood")


# --- when things go right ---

def test_an_ai_answer(fake):
    got = ask()
    assert (got["status"], got["source"], got["note"]) == ("answered", "ai", None)
    assert re.match(r"It is ahead lately, but it could be luck: LightGBM's average miss of \$[\d.]+, against \$[\d.]+ for assuming no change\. From 2012", got["answer"])
    assert got["evidence"][0]["link"] == "/track-record" and got["data_until"] == str(made_up_db.NEWEST)
    assert client.get("/assistant/status").json() == {"enabled": True, "ai": True}


def test_what_is_sent_to_the_ai(fake):
    ask("And this one?", screen={"name": "forecasts", "made_on": "2026-12-25"}, previous_question="Was it right?")
    first, second = fake.requests
    assert (first["model"], second["model"]) == ("openai/gpt-oss-20b", "openai/gpt-oss-120b")
    for sent in fake.requests:
        assert sent["reasoning_effort"] == "low" and sent["response_format"]["json_schema"]["strict"] is True
        assert sent["messages"][0]["role"] == "system"               # the fixed part first
    asked = json.loads(first["messages"][1]["content"])
    assert asked == {"today": "2027-01-02", "screen": {"name": "forecasts", "made_on": "2026-12-25"},
                     "previous_question": "Was it right?", "question": "And this one?"}
    assert "{verdict} = LightGBM is ahead" in second["messages"][1]["content"]


def test_strict_forms_are_what_groq_accepts():
    """Every field required, nothing extra allowed, at every level."""
    def walk(form):
        if form.get("type") == "object":
            assert set(form["required"]) == set(form["properties"]) and form["additionalProperties"] is False
            for inner in form["properties"].values():
                walk(inner)
        if form.get("type") == "array":
            walk(form["items"])
    walk(ai.choice_form())
    walk(ai.ANSWER_FORM)


def test_the_instructions_name_everything_there_is_to_choose():
    text = ai.instructions("choose")
    for word in [*lookups.LOOKUPS, *lookups.facts()["topics"], *ai.FIXED_REPLIES]:
        assert re.search(rf"\b{word}\b", text), word


@pytest.mark.parametrize("name", list(lookups.LOOKUPS))
def test_every_lookup_can_be_chosen(fake, name):       # G6
    fake.choose = choice(lookup(name, topic="drift"))
    fake.write = [{"answer": "Here it is."}]
    assert ask()["source"] == "ai"


def test_two_lookups(fake):
    fake.choose = choice(lookup("get_forecast", date="2026-10-01"), lookup("get_forecast", date="2026-10-02"))
    fake.write = [{"answer": "{lgbm_said} first, and {lgbm_said_2} a day later."}]
    got = ask()
    assert got["source"] == "ai" and len(got["evidence"]) == 2 and got["answer"].count("LightGBM forecast $") == 2


def test_a_corrected_second_try_is_shown(fake):        # G5
    fake.write = [{"answer": "The miss was $86.96."}, {"answer": GOOD}]
    assert ask()["source"] == "ai"
    assert "was refused: a digit outside a slot" in fake.requests[-1]["messages"][1]["content"]


def test_the_long_run_is_added_when_the_ai_leaves_it_out(fake):
    fake.write = [{"answer": "{verdict}."}]
    assert "From 2012 to 2026 LightGBM's error was 4.5% larger" in ask()["answer"]


# --- questions that never reach the writing model ---

@pytest.mark.parametrize("reply", ai.FIXED_REPLIES)
def test_fixed_replies(fake, reply):
    fake.choose = choice(reply=reply)
    got = ask()
    assert (got["answer"], got["source"]) == (simple.REPLIES[reply][0], "fixed")
    assert fake.count(ai.WRITER) == 0


def test_a_day_without_data(fake):
    fake.choose = choice(lookup("get_forecast", date="2026-11-14"))
    assert "no forecast made on Saturday" in ask()["answer"]
    assert fake.count(ai.WRITER) == 0


@pytest.mark.parametrize("question", sorted(service.SUGGESTED))      # G8
def test_suggested_questions_never_use_the_ai(fake, question):
    got = ask(question.capitalize())
    assert (got["source"], got["note"], fake.count()) == ("fixed", None, 0)


# --- when things go wrong ---

@pytest.mark.parametrize("write", [
    "The miss was $86.96.", "It is right about half of the time.", "Look at {made_up_slot}.", "<b>{verdict}</b>", "See https://evil.example.", "",
    "You should buy now, because {verdict}.", "I recommend waiting.", None, 5])
def test_wrong_twice(fake, write):                     # G4 and G5
    fake.write = [{"answer": write}]
    assert fell_back(ask("How accurate is the model?"), "refused")
    assert fake.count(ai.WRITER) == 2


@pytest.mark.parametrize("chosen", [
    choice(), choice(lookup("drop_table")), choice(lookup("get_forecast", date="soon")), choice(lookup("get_forecast", date="2026-02-30")),
    choice(lookup("find_forecasts", limit=500)), choice(lookup("get_project_facts", topic="secrets")), choice(lookup("get_project_facts")),
    choice(lookup("get_price_history", start="2026-12-02", end="2026-12-01")), {"reply": "lookup"}, {"reply": "lookup", "lookups": "all"},
    {"reply": "lookup", "lookups": ["get_forecast"]}, "not json", "[]", ""])
def test_a_bad_choice(fake, chosen):                   # G6
    fake.choose = chosen
    assert fell_back(ask("How accurate is the model?"), "unavailable")
    assert fake.count(ai.WRITER) == 0


ERROR = {"error": {"message": "refused"}}


@pytest.mark.parametrize("problem, note", [
    (httpx.ConnectTimeout("slow"), "unavailable"), (httpx.ReadTimeout("slow"), "unavailable"), (httpx.ConnectError("down"), "unavailable"),
    (httpx.Response(500, json=ERROR), "unavailable"), (httpx.Response(503, text="<html>"), "unavailable"),
    (httpx.Response(401, json=ERROR), "unavailable"), (httpx.Response(404, json=ERROR), "unavailable"),      # bad key, retired model
    (httpx.Response(429, json=ERROR, headers={"retry-after": "12"}), "unavailable"), (httpx.Response(429, json=ERROR), "unavailable"),
    (httpx.Response(429, json=ERROR, headers={"retry-after": "30000"}), "resting")])
@pytest.mark.parametrize("model", ["choose", "write"])
def test_the_service_fails(fake, model, problem, note):       # G7
    setattr(fake, model, problem if model == "choose" else [problem])
    assert fell_back(ask("How accurate is the model?"), note)
    assert fake.count() == (1 if model == "choose" else 2)            # never tried again by itself


def test_after_a_limit_the_ai_is_left_alone(fake, monkeypatch):
    now = [1_800_000_000.0]
    monkeypatch.setattr(limits, "clock", lambda: now[0])
    fake.choose = httpx.Response(429, json=ERROR, headers={"retry-after": "120"})
    ask("How accurate is the model?")
    assert fell_back(ask("Is it good?"), "unavailable") and fake.count() == 1
    now[0] += 121
    fake.choose = choice(lookup("get_track_record"))
    assert ask("Is it good?")["source"] == "ai"


def test_the_time_limit_covers_all_requests(fake, monkeypatch):
    now = [100.0]
    monkeypatch.setattr(ai.time, "monotonic", lambda: now[0])
    answer = fake.__class__.__call__
    def slow(self, request):
        now[0] += 14.8
        return answer(self, request)
    monkeypatch.setattr(FakeGroq, "__call__", slow)
    assert fell_back(ask("How accurate is the model?"), "unavailable")
    assert fake.count() == 1                           # no time is left for the second request


def test_without_a_key_nothing_is_sent(fake, monkeypatch):    # G11
    for empty in ("", "  "):
        monkeypatch.setenv("GROQ_API_KEY", empty)
        got = ask("How accurate is the model?")
        assert (got["source"], got["note"], fake.count()) == ("fixed", None, 0)


# --- G9: limits ---

def visitor_asks(who, question):
    return client.post("/assistant/ask", json={"question": question}, headers={"CF-Connecting-IP": who}).json()


def test_three_ai_questions_a_minute_for_the_site(fake, monkeypatch):
    monkeypatch.setenv("VISITOR_HEADER", "CF-Connecting-IP")
    got = [visitor_asks(f"192.0.2.{i}", f"How accurate is it, version {'x' * i}?") for i in range(1, 5)]
    assert [g["source"] for g in got] == ["ai", "ai", "ai", "fixed"]
    assert fell_back(got[3], "busy")


def test_visitors_are_counted_separately(fake, monkeypatch):
    monkeypatch.setenv("VISITOR_HEADER", "CF-Connecting-IP")
    for i in range(5):
        assert visitor_asks("192.0.2.1", f"Is it good {'x' * i}?")["status"] == "answered"
    assert "Please wait a minute" in visitor_asks("192.0.2.1", "Is it good, again?")["answer"]
    assert visitor_asks("192.0.2.2", "Is it good, again?")["status"] == "answered"
    assert visitor_asks("192.0.2.1", "What is drift?")["status"] == "answered"       # suggested questions are never held back


def test_a_missing_header_does_not_make_everyone_one_visitor(fake, monkeypatch):
    monkeypatch.setenv("VISITOR_HEADER", "CF-Connecting-IP")
    for i in range(8):
        assert ask(f"Is it good {'x' * i}?")["status"] == "answered"


def test_daily_limits():
    now = [1_800_000_000.0]
    book = Limits(clock=lambda: now[0])
    def later(who):
        now[0] += 25
        return book.refuse_ai(who)
    assert [later("a") for _ in range(16)] == [None] * 15 + ["resting"]
    assert [later(f"visitor {i}") for i in range(56)] == [None] * 55 + ["resting"]        # 15 + 55 = 70
    now[0] += 86400
    assert later("a") is None


def test_old_visitors_are_forgotten():
    book = Limits()
    for i in range(limits_file.MOST_VISITORS + 10):
        book.too_many(str(i))
    assert len(book.visitor_times) == limits_file.MOST_VISITORS


def test_a_repeated_question_is_not_asked_twice(fake, tmp_path):
    first = ask("How accurate is it?")
    assert ask("  HOW accurate is it? ") == first and fake.count() == 2
    ask("How accurate is it?", screen={"name": "forecasts", "made_on": "2026-12-25"})      # "it" may mean something else there
    assert fake.count() == 4
    path = tmp_path / "test.duckdb"
    import os
    os.utime(path, (1, 1))                             # new data
    ask("How accurate is it?")
    assert fake.count() == 6


def test_an_answer_from_while_the_ai_was_away_is_not_kept(fake):
    fake.choose = httpx.Response(500, json=ERROR)
    ask("How accurate is it?")
    fake.choose = choice(lookup("get_track_record"))
    assert ask("How accurate is it?")["source"] == "ai"


# --- G13: the log ---

def test_the_log_keeps_no_question_address_or_key(fake, monkeypatch, caplog):
    monkeypatch.setenv("VISITOR_HEADER", "CF-Connecting-IP")
    with caplog.at_level(logging.DEBUG):
        visitor_asks("192.0.2.77", "Is Zebediah right?")
        fake.write = [{"answer": "Zebediah has 5."}]
        visitor_asks("192.0.2.77", "Is Zebediah wrong?")
        fake.choose = httpx.Response(401, json={"error": {"message": f"bad key {KEY}"}})
        visitor_asks("192.0.2.77", "Is Zebediah good?")
    lines = [json.loads(r.getMessage()) for r in caplog.records if r.name == "assistant"]
    assert [(l["topic"], l["source"], l["tokens"], l["check"]) for l in lines] == [
        ("accuracy", "ai", 200, "passed"), ("not_understood", "fixed", 300, "a digit outside a slot"), ("not_understood", "fixed", 0, "error 401")]
    ours = "\n".join(r.getMessage() for r in caplog.records if not r.name.startswith(("httpx", "httpcore", "groq", "asyncio")))
    for secret in ("Zebediah", "192.0.2.77", KEY):
        assert secret not in ours


def test_the_ai_clients_own_log_is_quiet():
    """Groq's client writes whole requests to its log at the DEBUG level, so that level must stay off."""
    assert logging.getLogger("groq").getEffectiveLevel() > logging.DEBUG


def test_every_fixed_sentence_passes_the_same_check_as_the_ai(fake):
    """The version without AI may not hide a figure outside a slot either: fill() checks it too."""
    with pytest.raises(slots.Rejected):
        slots.fill("It was 5.", {})
    assert routes.MAX_LENGTH == 300


def test_no_fixed_reply_counts_as_advice():
    assert not any(marking.ADVICE.search(text) for text, _ in simple.REPLIES.values())
