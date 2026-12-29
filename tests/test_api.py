from datetime import date, timedelta

import duckdb
import pytest
from fastapi.testclient import TestClient

from api.main import app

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
        "status": "ok", "last_forecast": str(date.today()), "days_old": 0}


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
