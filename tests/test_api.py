from datetime import date, timedelta

import duckdb
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.main import allow_dashboard, app

client = TestClient(app)


@pytest.fixture
def db(tmp_path, monkeypatch):
    path = str(tmp_path / "test.duckdb")
    old, new = date.today() - timedelta(days=30), date.today()
    with duckdb.connect(path) as con:
        con.execute("""CREATE TABLE prediction_log (
            made_on DATE, model VARCHAR, horizon INTEGER, base_price DOUBLE,
            pred_price DOUBLE, actual_price DOUBLE, abs_error DOUBLE)""")
        con.executemany("INSERT INTO prediction_log VALUES (?, ?, 5, ?, ?, ?, ?)", [
            [old, "naive", 100, 100, 104, 4], [old, "lgbm", 100, 103, 104, 1],
            [new, "naive", 110, 110, None, None], [new, "lgbm", 110, 112, None, None]])
    monkeypatch.setenv("COMMODITY_DB", path)
    return path


def test_health(db):
    assert client.get("/health").json() == {
        "status": "ok", "last_forecast": str(date.today()), "days_old": 0,
        "commodities": {"gold": {"last_forecast": str(date.today()), "days_old": 0, "stale": False, "trial": False, "active": True}}}


def test_forecast_returns_only_the_newest_day(db):
    body = client.get("/forecast").json()
    assert body["made_on"] == str(date.today())
    assert body["predictions"] == {"naive": 110, "lgbm": 112}


def test_forecast_works_before_the_range_table_exists(db):
    assert client.get("/forecast").json()["range"] is None


def test_forecast_includes_the_newest_range(db):
    with duckdb.connect(db) as con:
        con.execute("""CREATE TABLE forecast_range (
            made_on DATE, model VARCHAR, level DOUBLE, low DOUBLE, high DOUBLE)""")
        con.executemany("INSERT INTO forecast_range VALUES (?, 'ensemble', 0.8, ?, ?)", [
            [date.today() - timedelta(days=30), 90, 110], [date.today(), 105, 119]])
    assert client.get("/forecast").json()["range"] == {
        "model": "ensemble", "level": 0.8, "low": 105, "high": 119}


def test_history_filters_and_limits(db):
    rows = client.get("/history", params={"model": "lgbm"}).json()
    assert [r["abs_error"] for r in rows] == [None, 1]
    assert len(client.get("/history", params={"limit": 3}).json()) == 3
    assert client.get("/history", params={"limit": 0}).status_code == 422
    assert client.get("/history", params={"model": "ensemble"}).json() == []
    assert client.get("/history", params={"model": "other"}).status_code == 422


def test_missing_database_is_a_503(tmp_path, monkeypatch):
    monkeypatch.setenv("COMMODITY_DB", str(tmp_path / "nothing.duckdb"))
    assert client.get("/health").status_code == 503
    assert client.get("/monitoring").status_code == 503


EMPTY_MONITORING = {"checks": [], "last_retrain": None, "earlier_retrain": None, "range": {"scored": 0, "inside": 0}}


def test_monitoring_before_any_table_exists(db):
    assert client.get("/monitoring").json() == EMPTY_MONITORING


def test_monitoring_with_empty_tables(db):
    with duckdb.connect(db) as con:
        con.execute("CREATE TABLE monitor_log (checked_on DATE, lgbm_mape DOUBLE, naive_mape DOUBLE, error_alarm BOOLEAN)")
        con.execute("CREATE TABLE drift_log (checked_on DATE, drift_share DOUBLE, drift_alarm BOOLEAN)")
        con.execute("CREATE TABLE retrain_log (data_day DATE)")
        con.execute("CREATE TABLE forecast_range (made_on DATE, model VARCHAR, inside BOOLEAN)")
    assert client.get("/monitoring").json() == EMPTY_MONITORING


def test_an_earlier_retrain_is_shown_until_the_log_has_one(db):
    with duckdb.connect(db) as con:
        con.execute("CREATE TABLE retrain_log (data_day DATE)")
        con.execute("CREATE TABLE retrain_result (run_id VARCHAR, commodity VARCHAR, data_day DATE)")
        con.execute("INSERT INTO retrain_result VALUES ('a', 'gold', '2026-12-10'), ('b', 'gold', NULL), ('c', 'silver', '2026-12-20')")
    body = client.get("/monitoring").json()
    assert (body["last_retrain"], body["earlier_retrain"]) == (None, "2026-12-10")
    with duckdb.connect(db) as con:
        con.execute("INSERT INTO retrain_log VALUES ('2026-12-18')")
    body = client.get("/monitoring").json()
    assert (body["last_retrain"], body["earlier_retrain"]) == ("2026-12-18", None)


def test_monitoring_returns_the_last_check_of_each_day(db):
    with duckdb.connect(db) as con:
        con.execute("CREATE TABLE monitor_log (checked_on DATE, lgbm_mape DOUBLE, naive_mape DOUBLE, error_alarm BOOLEAN)")
        con.executemany("INSERT INTO monitor_log VALUES (?, ?, ?, ?)", [
            ["2026-12-22", 9.9, 1.0, True], ["2026-12-21", None, None, False], ["2026-12-22", 2.04, 3.13, False]])
        con.execute("CREATE TABLE drift_log (checked_on DATE, drift_share DOUBLE, drift_alarm BOOLEAN)")
        con.executemany("INSERT INTO drift_log VALUES (?, ?, ?)", [
            ["2026-12-22", 0.1, False], ["2026-12-22", 0.67, True], ["2026-12-23", 0.5, True]])
        con.execute("CREATE TABLE retrain_log (data_day DATE)")
        con.execute("INSERT INTO retrain_log VALUES ('2026-11-02'), ('2026-12-18'), ('2026-12-01')")
        con.execute("CREATE TABLE forecast_range (made_on DATE, model VARCHAR, inside BOOLEAN)")
        con.execute("INSERT INTO forecast_range VALUES ('2026-12-01', 'ensemble', true), "
                    "('2026-12-02', 'ensemble', false), ('2026-12-03', 'ensemble', NULL)")
    body = client.get("/monitoring").json()
    assert body["checks"] == [
        {"checked_on": "2026-12-21", "lgbm_mape": None, "naive_mape": None, "error_alarm": False,
         "drift_share": None, "drift_alarm": None},
        {"checked_on": "2026-12-22", "lgbm_mape": 2.04, "naive_mape": 3.13, "error_alarm": False,
         "drift_share": 0.67, "drift_alarm": True},
        {"checked_on": "2026-12-23", "lgbm_mape": None, "naive_mape": None, "error_alarm": None,
         "drift_share": 0.5, "drift_alarm": True}]
    assert body["last_retrain"] == "2026-12-18"
    assert body["range"] == {"scored": 2, "inside": 1}


def small_app(addresses):
    other = FastAPI()
    allow_dashboard(other, addresses)
    other.get("/x")(lambda: "ok")
    return TestClient(other)


ALLOWED = "access-control-allow-origin"
HOME = "https://dashboard.example"


def test_only_the_dashboards_address_may_read():
    api = small_app(f" {HOME}/ , http://localhost:4173")
    assert api.get("/x", headers={"origin": HOME}).headers[ALLOWED] == HOME
    assert api.get("/x", headers={"origin": "http://localhost:4173"}).headers[ALLOWED] == "http://localhost:4173"
    assert ALLOWED not in api.get("/x", headers={"origin": "https://other.example"}).headers


def test_no_setting_allows_no_address():
    for address in (HOME, "null", ""):
        assert ALLOWED not in small_app("").get("/x", headers={"origin": address}).headers
        assert ALLOWED not in client.get("/", headers={"origin": address}).headers


def test_writing_is_allowed_only_for_questions():
    """A2: a page may send a question, which changes nothing in the database. Nothing else."""
    api = small_app(HOME)
    for method in ("POST", "PUT", "DELETE", "PATCH"):
        asked = api.options("/x", headers={"origin": HOME, "access-control-request-method": method})
        assert asked.status_code == 400
        assert client.request(method, "/history").status_code == 405
        asked = client.options("/assistant/ask", headers={"origin": HOME, "access-control-request-method": method})
        assert ALLOWED not in asked.headers                 # this app allows no address
    api.app.post("/assistant/ask")(lambda: "ok")
    for method, code in [("POST", 200), ("GET", 400), ("DELETE", 400)]:
        asked = api.options("/assistant/ask", headers={"origin": HOME, "access-control-request-method": method,
                                                       "access-control-request-headers": "content-type"})
        assert asked.status_code == code
    assert api.options("/assistant/ask", headers={"origin": "https://other.example",
                                                  "access-control-request-method": "POST"}).status_code == 400
