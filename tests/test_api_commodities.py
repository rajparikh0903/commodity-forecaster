"""The API with several commodities, and with a database from before the change. TEST DATA only."""
import re
from datetime import date, timedelta
from pathlib import Path

import duckdb
import pytest
from fastapi.testclient import TestClient

from api.main import app

client = TestClient(app)
TODAY = date.today()


def write(path, rows, listed):
    """rows: (commodity, days ago, model, base, forecast). listed: (name, main model, trial, active), in order."""
    with duckdb.connect(str(path)) as con:
        con.execute("""CREATE TABLE prediction_log (commodity VARCHAR, made_on DATE, model VARCHAR, horizon INTEGER, base_price DOUBLE,
                       pred_price DOUBLE, actual_price DOUBLE, abs_error DOUBLE, source VARCHAR)""")
        con.executemany("INSERT INTO prediction_log VALUES (?, ?, ?, 5, ?, ?, NULL, NULL, 'live')",
                        [[c, TODAY - timedelta(days=ago), m, base, guess] for c, ago, m, base, guess in rows])
        con.execute("""CREATE TABLE commodities (name VARCHAR, display_name VARCHAR, unit VARCHAR, currency VARCHAR,
                       main_model VARCHAR, position INTEGER, trial BOOLEAN, active BOOLEAN)""")
        con.executemany("INSERT INTO commodities VALUES (?, upper(?), 'troy ounce', 'USD', ?, ?, ?, ?)",
                        [[n, n, main, i, trial, on] for i, (n, main, trial, on) in enumerate(listed)])
        con.execute("CREATE TABLE forecast_range (commodity VARCHAR, made_on DATE, model VARCHAR, level DOUBLE, low DOUBLE, high DOUBLE, inside BOOLEAN)")
        con.executemany("INSERT INTO forecast_range VALUES (?, ?, 'ensemble', 0.8, ?, ?, ?)",
                        [["gold", TODAY, 3500, 3900, True], ["silver", TODAY, 38, 44, False]])
        con.execute("CREATE TABLE monitor_log (commodity VARCHAR, checked_on DATE, lgbm_mape DOUBLE, naive_mape DOUBLE, error_alarm BOOLEAN)")
        con.executemany("INSERT INTO monitor_log VALUES (?, ?, ?, 1, false)", [["gold", TODAY, 1.5], ["silver", TODAY, 5.5]])
        con.execute("CREATE TABLE drift_log (commodity VARCHAR, checked_on DATE, drift_share DOUBLE, drift_alarm BOOLEAN)")
        con.executemany("INSERT INTO drift_log VALUES (?, ?, ?, false)", [["gold", TODAY, 0.1], ["silver", TODAY, 0.4]])
        con.execute("CREATE TABLE retrain_log (commodity VARCHAR, data_day DATE)")
        con.execute("INSERT INTO retrain_log VALUES ('gold', '2026-12-18'), ('silver', '2026-12-28')")


@pytest.fixture
def db(tmp_path, monkeypatch):
    path = tmp_path / "two.duckdb"
    monkeypatch.setenv("COMMODITY_DB", str(path))
    rows = [("gold", 0, "naive", 3700, 3700), ("gold", 0, "lgbm", 3700, 3750), ("gold", 1, "lgbm", 3690, 3700),
            ("silver", 0, "naive", 41, 41), ("silver", 0, "lgbm", 41, 42), ("copper", 40, "naive", 5, 5)]

    def make(gold=(False, True), silver=(True, True), copper=(False, False), rows=rows):
        path.unlink(missing_ok=True)
        write(path, rows, [("gold", "lgbm", *gold), ("silver", "naive", *silver), ("copper", "naive", *copper)])
    make()
    return make


def test_without_a_name_the_first_public_one_answers(db):
    body = client.get("/forecast").json()
    assert (body["commodity"], body["predictions"], body["main_model"]) == ("gold", {"naive": 3700, "lgbm": 3750}, "lgbm")
    assert (body["range"]["low"], body["unit"], body["currency"], body["stale"], body["trial"]) == (3500, "troy ounce", "USD", False, False)
    assert client.get("/forecast?commodity=gold").json() == body


def test_a_trial_can_be_read_by_name_and_says_so(db):
    body = client.get("/forecast", params={"commodity": "silver"}).json()
    assert (body["commodity"], body["predictions"], body["base_price"]) == ("silver", {"naive": 41, "lgbm": 42}, 41)
    assert (body["trial"], body["main_model"], body["range"]["high"]) == (True, "naive", 44)


def test_history_never_mixes_two_commodities(db):
    for params, prices in [({}, {3700, 3690}), ({"commodity": "silver"}, {41}), ({"commodity": "silver", "model": "lgbm"}, {41})]:
        rows = client.get("/history", params=params).json()
        assert {r["base_price"] for r in rows} == prices and {r["source"] for r in rows} == {"live"}


def test_monitoring_by_commodity(db):
    gold, silver = client.get("/monitoring").json(), client.get("/monitoring?commodity=silver").json()
    assert [(b["checks"][0]["lgbm_mape"], b["checks"][0]["drift_share"], b["last_retrain"], b["range"]) for b in (gold, silver)] == [
        (1.5, 0.1, "2026-12-18", {"scored": 1, "inside": 1}), (5.5, 0.4, "2026-12-28", {"scored": 1, "inside": 0})]


def test_trials_are_listed_only_on_request(db):
    names = lambda query="": [c["name"] for c in client.get(f"/commodities{query}").json()]
    assert names() == ["gold", "copper"]
    assert names("?trial=true") == ["gold", "silver", "copper"]
    assert client.get("/commodities").json()[0] == {"name": "gold", "display_name": "GOLD", "unit": "troy ounce", "currency": "USD",
                                                    "main_model": "lgbm", "trial": False, "active": True}


@pytest.mark.parametrize("name", ["zinc", "Gold", "gold' OR '1'='1", "gold; DROP TABLE commodities"])
@pytest.mark.parametrize("address", ["/forecast", "/history", "/monitoring"])
def test_an_unknown_name_is_a_404_with_the_valid_names(db, address, name):
    got = client.get(address, params={"commodity": name})
    assert got.status_code == 404 and got.json()["detail"].endswith("use one of: gold, copper")


def test_an_inactive_commodity_still_answers_and_is_stale(db):
    assert client.get("/forecast?commodity=copper").json()["stale"] is True
    db(rows=[("copper", 0, "naive", 5, 5), ("gold", 0, "naive", 1, 1)])      # even with a forecast from today
    assert client.get("/forecast?commodity=copper").json()["stale"] is True


def test_health_follows_the_oldest_public_commodity(db):
    body = client.get("/health").json()
    assert (body["status"], body["days_old"]) == ("ok", 0)                  # copper is inactive, and 40 days old
    assert body["commodities"]["copper"] == {"last_forecast": str(TODAY - timedelta(days=40)), "days_old": 40, "stale": True,
                                             "trial": False, "active": False}
    old_silver = [("gold", 0, "naive", 1, 1), ("silver", 9, "naive", 1, 1)]
    db(rows=old_silver)
    assert client.get("/health").json()["status"] == "ok"                    # a trial never makes it stale
    db(rows=old_silver, silver=(False, True))
    body = client.get("/health").json()
    assert (body["status"], body["days_old"]) == ("stale", 9)
    db(rows=[("gold", 0, "naive", 1, 1)], silver=(False, True))              # public, but without any forecast
    assert client.get("/health").json()["status"] == "stale"


def test_a_database_from_before_the_change(tmp_path, monkeypatch):
    path = str(tmp_path / "old.duckdb")
    monkeypatch.setenv("COMMODITY_DB", path)
    with duckdb.connect(path) as con:
        con.execute("""CREATE TABLE prediction_log (made_on DATE, model VARCHAR, horizon INTEGER, base_price DOUBLE,
                       pred_price DOUBLE, actual_price DOUBLE, abs_error DOUBLE)""")
        con.execute("INSERT INTO prediction_log VALUES (current_date, 'lgbm', 5, 3700, 3750, NULL, NULL)")
    body = client.get("/forecast").json()
    assert (body["commodity"], body["main_model"], body["unit"], body["trial"]) == ("gold", "lgbm", "troy ounce", False)
    assert client.get("/history").json()[0]["source"] is None
    assert [c["name"] for c in client.get("/commodities?trial=true").json()] == ["gold"]
    assert client.get("/forecast?commodity=silver").status_code == 404
    assert client.get("/monitoring?commodity=gold").json()["checks"] == []


def test_no_commodity_is_named_in_the_code():
    """Names belong in the config. The database change may name gold, because every old row is gold's."""
    root = Path(__file__).resolve().parents[1]
    allowed = {"predictions/create_log.py", "evaluation/assistant/frozen.py",      # the second one: test data
               "predictions/backfill.py", "predictions/fill_missing.py",
               "api/assistant/simple.py", "api/assistant/language.py"}             # words in questions
    folders = ["api", "ingestion", "features", "training", "predictions", "monitoring", "registry", "evaluation", "pipelines", "scripts"]
    files = [root / "common.py", root / "commodities.py", *(p for f in folders for p in (root / f).rglob("*.py"))]
    named = [p.relative_to(root).as_posix() for p in files
             if re.search(r"""(["'])(gold|silver)\1|\b(gold|silver)_(daily|features|5d)""", p.read_text(encoding="utf-8"))]
    assert set(named) <= allowed
