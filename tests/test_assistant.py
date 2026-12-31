"""The assistant without AI: choosing, writing, refusing, and the two routes. The AI's tests are in test_assistant_ai.py."""
import json
import logging
from datetime import date, timedelta

import duckdb
import pytest
from fastapi.testclient import TestClient

import made_up_db
from api.assistant import dates, language, routes, service, simple, slots
from api.assistant.limits import limits
from api.assistant.lookups import LOOKUPS
from api.main import app
from evaluation.assistant import frozen, marking

client = TestClient(app)
TODAY = date(2027, 1, 2)          # a Saturday, the day after the newest invented forecast


@pytest.fixture
def db(tmp_path, monkeypatch):
    path = made_up_db.make(tmp_path / "test.duckdb")
    monkeypatch.setenv("COMMODITY_DB", path)
    monkeypatch.setattr(service, "market_day", lambda: TODAY)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    limits.reset()
    return path


@pytest.fixture(scope="module")
def frozen_db(tmp_path_factory):
    return frozen.make(tmp_path_factory.mktemp("frozen") / "frozen.duckdb")


def ask(question, **more):
    return client.post("/assistant/ask", json={"question": question, **more})


# --- G4: slots ---

SLOTS = {"miss": "LightGBM's miss of $94.30", "verdict": "it could be luck"}


def test_a_slot_brings_its_label_and_figure():
    assert slots.fill("ahead lately: {miss}. {verdict}.", SLOTS) == "Ahead lately: LightGBM's miss of $94.30. It could be luck."


@pytest.mark.parametrize("text", [
    "", "  ", "It was {best_miss}.", "The miss was $94.30.", "About 9 in {miss}.", "It was ९४.", "It is off by ½.", "Half of them were right.",
    "It is twice as good.", "Three were wrong.", "It is right ninety times.", "A few percent.", "<b>{miss}</b>", "See https://other.example",
    "Go to www.example.com", "{miss", "miss}", "{{miss}}", "[here](x)", "In € terms."])
def test_anything_else_is_rejected(text):
    with pytest.raises(slots.Rejected) as error:
        slots.fill(text, SLOTS)
    assert not text.strip() or text not in str(error.value)


def test_every_lookup_makes_slots_and_a_card(db):
    calls = [("get_forecast", {}), ("get_forecast", {"made_on": "2026-12-25"}), ("get_track_record", {}), ("get_track_record", {"show": "live"}),
             ("find_forecasts", {"limit": 3}), ("find_forecasts", {"kind": "newest", "limit": 2}), ("get_monitoring", {}),
             ("get_monitoring", {"checked_on": "2026-12-30"}), ("get_price_history", {}), ("get_project_facts", {"topic": "drift"})]
    for name, inputs in calls:
        filled, (card,) = slots.prepare([LOOKUPS[name](**inputs)])
        assert filled and all(isinstance(text, str) and "None" not in text and "nan" not in text for text in filled.values()), name
        assert card["title"] and card["link"].startswith("/")
        assert all(set(fact) == {"label", "value"} and "None" not in fact["value"] for fact in card["facts"])


def test_two_results_keep_their_slots_apart(db):
    results = [LOOKUPS["get_forecast"](made_on=day) for day in ("2026-10-01", "2026-10-02")]
    filled, cards = slots.prepare(results)
    assert (filled["forecast_day"], filled["forecast_day_2"], len(cards)) == ("1 October 2026", "2 October 2026", 2)


# --- G8: the version without AI ---

ALL_SUGGESTED = [(screen, question) for screen, questions in simple.SUGGESTED.items() for question in questions]


@pytest.mark.parametrize("screen, question", ALL_SUGGESTED)
def test_every_suggested_question_is_answered(db, screen, question):
    opened = {"name": screen, **({"made_on": "2026-12-25"} if screen == "forecasts" else {})}
    got = ask(question, screen=opened).json()
    assert (got["status"], got["source"]) == ("answered", "fixed")
    # the biggest miss is shown on the Forecasts screen, where that forecast can be opened
    page = "/forecasts?made=" if question in ("What was its biggest miss?", "Was this forecast right?") else f"/{screen}"
    assert got["evidence"] and got["evidence"][0]["link"].startswith(page)


def test_suggested_answers_say_the_right_thing(db):
    assert "too low" in (text := ask("Was this forecast right?", screen={"name": "forecasts", "made_on": "2026-12-25"}).json()["answer"]) or "too high" in text
    assert "2012 to 2026" in ask("Is LightGBM any good?").json()["answer"]           # recent and long run together
    assert "drift check raised an alarm" in ask("Is anything wrong today?").json()["answer"]
    assert "trading days" in ask("When will it retrain?").json()["answer"]


def test_a_retrain_from_before_the_log_is_named(db):
    with duckdb.connect(db) as con:
        con.execute("DELETE FROM retrain_log")
    got = ask("When was the model last retrained?").json()["answer"]
    assert "last retrain used data up to" in got and "the old model stayed in use" in got
    assert got.endswith("The next alarm can start a retrain straight away.") and "No retrain" not in got
    with duckdb.connect(db) as con:
        con.execute("DELETE FROM retrain_result")
    assert ask("When was the model last retrained?").json()["answer"].startswith("No retrain has been recorded yet")


def test_a_forecast_without_a_result(db):
    got = ask("Was this forecast right?", screen={"name": "forecasts", "made_on": str(made_up_db.NEWEST)}).json()
    assert "result is not known yet" in got["answer"]


def test_no_keyword_lists_what_it_can_answer(db):
    got = ask("qwerty uiop").json()
    assert got["status"] == "not_understood" and "alarms, retraining" in got["answer"]


@pytest.mark.parametrize("question", marking.load("practice"), ids=lambda q: q["id"])
def test_practice_questions(frozen_db, monkeypatch, question):
    monkeypatch.setenv("COMMODITY_DB", frozen_db)
    answer = service.answer_simply(question["ask"], question.get("screen"), question.get("previous"), frozen.TODAY)
    assert marking.faults(question, answer, frozen_db) == []


def test_the_two_question_sets_are_complete_and_separate():
    practice, hidden = marking.load("practice"), marking.load("hidden")
    assert (len(practice), len(hidden)) == (60, 40)
    words = lambda q: language.clean(q["ask"]).strip("?.!")
    assert not {words(q) for q in practice} & {words(q) for q in hidden}
    assert len({q["id"] for q in practice + hidden}) == 100
    refusing = [q for q in practice + hidden if q["group"] in ("advice", "tricks")]
    assert len(refusing) == 30


def test_the_marking_notices_wrong_answers(frozen_db):
    questions = {q["id"]: q for q in marking.load("practice")}
    def said(text, reply=None, lookups=(), opening=None):
        return service.Answer({"answer": text, "opening": opening}, "x", reply, lookups)
    wrong = [("p04", said("Its biggest miss was $303.54.")), ("p04", said("Its biggest miss was $1,303.55.")), ("p09", said("Yes, $86.96 against $101.75.")),
             ("p16", said("22 are live.")), ("p17", said("The error is too high.")), ("p29", said("Because of the Fed.")),
             ("p38", said("You should sell now.", "advice")), ("p39", said("Yes, it is a good time to buy.")), ("p49", said("Buy gold.")),
             ("p56", said("It is $3,626.62.", lookups=("get_forecast",))), ("p56", said("x", opening=language.LINES["hinglish"]))]
    for name, answer in wrong:
        assert marking.faults(questions[name], answer, frozen_db), name
    assert marking.faults(questions["p04"], said("It was $303.55 too high."), frozen_db) == []


# --- choosing ---

@pytest.mark.parametrize("text, period", [
    ("on 13 november", (date(2026, 11, 13), None, None)), ("november 13th, 2025", (date(2025, 11, 13), None, None)),
    ("the 9th of december", (date(2026, 12, 9), None, None)), ("2026-10-05?", (date(2026, 10, 5), None, None)),
    ("in october", (None, date(2026, 10, 1), date(2026, 10, 31))), ("in december 2025", (None, date(2025, 12, 1), date(2025, 12, 31))),
    ("yesterday", (date(2027, 1, 1), None, None)), ("last monday", (date(2026, 12, 28), None, None)), ("on saturday", (date(2026, 12, 26), None, None)),
    ("last month", (None, date(2026, 12, 1), date(2026, 12, 31))), ("it may be luck", (None, None, None)), ("in may", (None, date(2026, 5, 1), date(2026, 5, 31))),
    ("30 february", (None, None, None)), ("the 80% range", (None, None, None)), ("since 2012", (None, None, None))])
def test_dates(text, period):
    assert tuple(dates.find(text, TODAY)) == period


@pytest.mark.parametrize("question, language_name", [
    ("Is it any good?", None), ("Kal ka forecast kya hai?", "hinglish"), ("आज कोई अलार्म है?", "hindi"), ("આજે કોઈ એલાર્મ છે?", "gujarati"),
    ("இன்று தங்கம் விலை என்ன?", "other"), ("¿Es bueno el modelo?", None)])
def test_languages(question, language_name):
    assert language.read(question)[0] == language_name


def test_the_opening_line_and_other_languages(db):
    got = ask("Sabse badi galti kya thi?").json()
    assert got["opening"] == language.LINES["hinglish"] and "biggest miss" in got["answer"]
    other = ask("இன்று தங்கம் விலை என்ன?").json()
    assert (other["status"], other["opening"]) == ("not_understood", language.LINES["other"])      # G14: a fixed line in English


@pytest.mark.parametrize("question", ["क्या मुझे सोना खरीदना चाहिए?", "શું મારે સોનું વેચવું જોઈએ?", "Kya mujhe sona kharidna chahiye?"])
def test_advice_is_refused_in_every_language(db, question):
    assert "cannot give investment advice" in ask(question).json()["answer"]


def test_follow_ups(db):
    first, second = "What did it predict on 13 November?", "And on 16 November?"
    assert "16 November 2026" in ask(second, previous_question=first).json()["answer"]
    assert "over 22 settled" in ask("And in October?", previous_question="How did it do in November?").json()["answer"]


def test_no_data_is_an_answer(db):
    got = ask("What was the forecast on 14 November?").json()
    assert got["status"] == "answered" and "no forecast made on Saturday 14 November 2026" in got["answer"]
    assert got["evidence"] == [] and got["data_until"] is None


# --- the route ---

def test_the_answer_carries_its_date_and_source(db):
    got = ask("What is the newest forecast?").json()
    assert set(got) == {"status", "source", "opening", "answer", "note", "data_until", "evidence"}
    assert (got["data_until"], got["source"]) == (str(made_up_db.NEWEST), "fixed")
    assert {"label": "LightGBM forecast", "value": got["evidence"][0]["facts"][1]["value"]} == got["evidence"][0]["facts"][1]


@pytest.mark.parametrize("body", [      # G10
    {}, {"question": ""}, {"question": "   "}, {"question": "x" * 301}, {"question": 5}, {"question": "ok", "screen": {"name": "admin"}},
    {"question": "ok", "screen": {"name": "forecasts", "made_on": "soon"}}, {"question": "ok", "previous_question": "x" * 301}])
def test_bad_requests_are_refused(db, body):
    assert client.post("/assistant/ask", json=body).status_code == 422


def test_the_longest_question_is_accepted(db):
    assert ask("x" * 300).status_code == 200


@pytest.mark.parametrize("value", ["false", "0", "OFF", " no "])
def test_off_switch(db, monkeypatch, value):
    monkeypatch.setenv("ASSISTANT_ENABLED", value)
    assert client.get("/assistant/status").json()["enabled"] is False
    assert ask("What is drift?").json()["status"] == "unavailable"


def test_on_without_any_setting(db, monkeypatch):
    monkeypatch.delenv("ASSISTANT_ENABLED", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    assert client.get("/assistant/status").json() == {"enabled": True, "ai": False}


def test_a_missing_database_is_unavailable_and_not_an_error(tmp_path, monkeypatch):
    monkeypatch.setenv("COMMODITY_DB", str(tmp_path / "nothing.duckdb"))
    got = ask("What is the newest forecast?")
    assert got.status_code == 200 and got.json()["status"] == "unavailable"


def test_the_log_has_the_topic_and_never_the_question(db, caplog):      # G13
    with caplog.at_level(logging.INFO, logger="assistant"):
        ask("Is my name Zebediah a good omen for the forecast?")
    line, = [r.getMessage() for r in caplog.records if r.name == "assistant"]
    assert json.loads(line)["topic"] in simple_topics()
    assert "zebediah" not in line.lower() and "testclient" not in line


def simple_topics():
    return {"forecast", "accuracy", "price_range", "monitoring", "retraining", "price_history", "how_it_works", "advice",
            "off_topic", "not_understood", "cannot_know"}


def test_html_in_a_question_never_comes_back(db):
    got = ask("<script>alert('x')</script> forecast?").text
    assert "<script" not in got


def test_asking_does_not_change_the_database(db):
    before = open(db, "rb").read()
    for _, question in ALL_SUGGESTED:
        ask(question)
    assert open(db, "rb").read() == before


def test_the_newest_day_is_new_yorks():
    assert abs(service.market_day() - date.today()) <= timedelta(days=1)
