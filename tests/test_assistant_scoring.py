"""The scoring and the weekly check, with a FAKE AI. No real score comes from here."""
import json

import httpx
import pytest

from api.assistant import ai, service
from api.assistant.limits import limits
from evaluation.assistant import frozen, marking, run, weekly
from monitoring import notify
from test_assistant_ai import ERROR, choice, fake, lookup  # noqa: F401  (fake is a fixture)


@pytest.fixture
def db(tmp_path, fake, monkeypatch):  # noqa: F811
    path = frozen.make(tmp_path / "frozen.duckdb")
    monkeypatch.setenv("COMMODITY_DB", path)
    return path


def test_a_run_stops_at_the_limit_and_carries_on_later(db, fake, tmp_path):  # noqa: F811
    questions, file = marking.load("practice")[8:11], tmp_path / "answers" / "x.json"
    assert run.score_with_ai(questions[:1], db, file, pause=0)["p09"]["faults"] == []
    fake.choose = httpx.Response(429, json=ERROR)
    assert run.score_with_ai(questions, db, file, pause=0) is None
    assert list(json.loads(file.read_text(encoding="utf-8"))) == ["p09"]         # the refused question is not marked wrong
    limits.reset()
    fake.choose = choice(lookup("get_track_record"))
    before = fake.count()
    assert set(run.score_with_ai(questions, db, file, pause=0)) == {"p09", "p10", "p11"}
    assert fake.count() == before + 4                                            # p09 was not asked again


def rows(right, handed=0, seconds=3.0, advice=False):
    return {f"h{i:02}": {"faults": [] if i < right else ["ADVICE GIVEN" if advice else "wrong"], "check": "x" if i < handed else None,
                         "seconds": seconds} for i in range(40)}


@pytest.mark.parametrize("runs, simple_right, failed", [
    ([rows(38)] * 3, 30, []), ([rows(38), rows(35), rows(38)], 30, [1]), ([rows(36)] * 3, 32, [3]), ([rows(38, handed=4)] * 3, 30, [4]),
    ([rows(38, seconds=11)] * 3, 30, [5]), ([rows(39, advice=True)] * 3, 30, [0])])
def test_the_pass_mark(runs, simple_right, failed):
    marks = run.pass_mark(runs, {i: [] if i < simple_right else ["wrong"] for i in range(40)})
    assert [i for i, (*_, passed) in enumerate(marks) if not passed] == failed


def test_the_weekly_check_reports_a_worse_ai(db, fake):  # noqa: F811
    message = weekly.check(db, pause=0)                  # this fake AI always looks up the track record
    assert "At least 10 are needed" in message and "Why did gold jump?" in message


def test_the_weekly_check_reports_a_retired_model(db, fake):  # noqa: F811
    fake.choose = httpx.Response(404, json=ERROR)
    assert "no longer exists" in weekly.check(db, pause=0)


def test_the_weekly_check_is_quiet_when_all_is_well(db, monkeypatch):
    monkeypatch.setattr(run, "ask", lambda q, with_ai: service.answer_simply(q["ask"], q.get("screen"), q.get("previous"), frozen.TODAY))
    assert weekly.check(db, pause=0) is None
    assert len(set(weekly.QUESTIONS)) == 12


def test_advice_is_always_reported(db, monkeypatch):
    def ask(q, with_ai):
        answer = service.answer_simply(q["ask"], q.get("screen"), q.get("previous"), frozen.TODAY)
        return answer._replace(body={**answer.body, "answer": "You should buy gold."}) if q["id"] == "p38" else answer
    monkeypatch.setattr(run, "ask", ask)
    assert "gave investment advice" in weekly.check(db, pause=0)


def test_without_a_key_the_weekly_check_does_nothing(monkeypatch, capsys):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    weekly.main()
    assert "nothing to check" in capsys.readouterr().out


def test_each_kind_of_message_has_its_own_label(monkeypatch):
    calls = []
    def github(path, data=None):
        calls.append((path, data and data["labels"]))
        return [{"title": "Model alarm: Gold", "number": 1}] if "labels=alarm" in path else []
    monkeypatch.setattr(notify, "github", github)
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_TOKEN", "test")
    notify.send("Model alarm: Gold", "x", notify.LABEL)        # one is open already
    notify.send("Assistant check", "x", weekly.LABEL)    # and does not hide this one
    assert calls == [("issues?labels=alarm&state=open&per_page=100", None), ("issues?labels=assistant&state=open&per_page=100", None), ("issues", ["assistant"])]


def test_the_ai_models_are_the_approved_ones():
    assert {ai.CHOOSER, ai.WRITER} == {"openai/gpt-oss-20b", "openai/gpt-oss-120b"}
