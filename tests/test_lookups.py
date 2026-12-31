from datetime import date

import duckdb
import pytest

import made_up_db
from api.assistant import lookups
from api.assistant.lookups import BadInput, LOOKUPS, NoData
from common import DRIFT_FEATURES, FEATURES
from made_up_db import NEWEST, SETTLED


@pytest.fixture
def db(tmp_path, monkeypatch):
    path = made_up_db.make(tmp_path / "test.duckdb")
    monkeypatch.setenv("COMMODITY_DB", path)
    return path


def sql(path, text):
    with duckdb.connect(path, read_only=True) as con:
        return con.execute(text).fetchone()


near = lambda value: pytest.approx(value, abs=0.0051)


# --- G1: figures against separate SQL ---

def test_newest_forecast(db):
    got = lookups.get_forecast()
    base, lgbm = sql(db, f"SELECT base_price, pred_price FROM prediction_log WHERE model = 'lgbm' AND made_on = '{NEWEST}'")
    assert (got["made_on"], got["newest"], got["live"], got["settled"]) == (NEWEST, True, True, False)
    assert (got["base_price_usd"], got["lgbm_forecast_usd"], got["lgbm_change_usd"]) == (near(base), near(lgbm), near(20))
    assert got["range"] == {"level_percent": 80, "low_usd": 1950, "high_usd": 2050, "held": None}
    assert got["due_on"] is None and "lgbm_miss_usd" not in got


def test_settled_forecast(db):
    day = SETTLED[-1][0]
    got = lookups.get_forecast(str(day))
    row = sql(db, f"""SELECT MAX(actual_price), MAX(pred_price - actual_price) FILTER (model = 'lgbm'),
                      MAX(pred_price - actual_price) FILTER (model = 'naive'),
                      MAX(pred_price - actual_price) FILTER (model = 'ensemble') FROM prediction_log WHERE made_on = '{day}'""")
    assert (got["actual_price_usd"], got["lgbm_miss_usd"], got["no_change_miss_usd"], got["ensemble_miss_usd"]) == tuple(near(v) for v in row)
    assert got["closer"] == ("lgbm" if abs(row[1]) < abs(row[2]) else "no_change")
    assert got["due_on"] == NEWEST and got["range"]["held"] is False
    assert lookups.get_forecast(SETTLED[0][0])["live"] is False


@pytest.mark.parametrize("show, where", [
    ("all", "TRUE"), ("live", "made_on >= '2026-12-18'"), ("backtest", "made_on < '2026-12-18'")])
def test_track_record(db, show, where):
    got = lookups.get_track_record(show)
    row = sql(db, f"""
        WITH p AS (SELECT made_on, ANY_VALUE(actual_price) a, ANY_VALUE(base_price) b,
                          MAX(abs_error) FILTER (model = 'lgbm') l, MAX(abs_error) FILTER (model = 'naive') n
                   FROM prediction_log WHERE actual_price IS NOT NULL AND {where} GROUP BY made_on)
        SELECT COUNT(*), COUNT(*) FILTER (made_on >= '2026-12-18'), AVG(l), AVG(n), AVG(l / a) * 100, AVG(n / a) * 100,
               AVG(n - l), COUNT(*) FILTER (ROUND(n, 2) > ROUND(l, 2)), MIN(made_on), MAX(made_on) FROM p""")
    assert (got["settled_forecasts"], got["live"], got["lgbm_average_miss_usd"], got["no_change_average_miss_usd"],
            got["lgbm_average_miss_percent"], got["no_change_average_miss_percent"], got["lgbm_advantage_usd"],
            got["lgbm_closer"], got["first_made_on"], got["last_made_on"]) == tuple(
                near(v) if isinstance(v, float) else v for v in row)
    assert got["live"] + got["backtest"] == got["settled_forecasts"]
    assert "2012 to 2026 LightGBM's error was 4.5% larger" in got["long_run"]      # always beside the recent result


def test_track_record_of_one_month(db):
    got = lookups.get_track_record(start="2026-11-01", end="2026-11-30")
    assert (got["settled_forecasts"],) == sql(db, """SELECT COUNT(*) FROM prediction_log WHERE model = 'lgbm'
        AND actual_price IS NOT NULL AND made_on BETWEEN '2026-11-01' AND '2026-11-30'""")
    assert [m["month"] for m in got["months"]] == ["2026-11"]
    assert got["advantage_95_interval_usd"] is None and got["verdict"].startswith("Too early to tell")


@pytest.mark.parametrize("kind, order", [("biggest_miss", "DESC"), ("smallest_miss", "ASC")])
@pytest.mark.parametrize("model", ["lgbm", "naive"])
def test_find_forecasts(db, kind, order, model):
    got = lookups.find_forecasts(kind, model, 10)
    with duckdb.connect(db, read_only=True) as con:
        sizes = con.execute(f"""SELECT ROUND(abs_error, 2) FROM prediction_log WHERE model = '{model}'
            AND abs_error IS NOT NULL ORDER BY abs_error {order} LIMIT 10""").fetchall()
    name = "lgbm" if model == "lgbm" else "no_change"
    assert [abs(f[f"{name}_miss_usd"]) for f in got["forecasts"]] == [near(s) for s, in sizes]


def test_find_newest_and_ensemble(db):
    got = lookups.find_forecasts("newest", limit=2)
    assert [f["made_on"] for f in got["forecasts"]] == made_up_db.OPEN_DAYS[:-3:-1]
    assert [f["made_on"] for f in lookups.find_forecasts(model="ensemble", limit=10)["forecasts"]] == [SETTLED[-1][0]]


def test_price_history(db):
    got = lookups.get_price_history("2026-11-01", "2026-11-30")
    period = "FROM gold_daily WHERE date BETWEEN '2026-11-01' AND '2026-11-30'"
    row = sql(db, f"SELECT COUNT(*), FIRST(close ORDER BY date), LAST(close ORDER BY date), MAX(close), MIN(close) {period}")
    assert (got["trading_days"], got["first_price_usd"], got["last_price_usd"],
            got["highest_price_usd"], got["lowest_price_usd"]) == tuple(near(v) for v in row)
    assert got["change_usd"] == near(row[2] - row[1])
    assert got["change_percent"] == pytest.approx((row[2] / row[1] - 1) * 100, abs=0.051)
    newest = lookups.get_price_history()
    assert (newest["last_day"], newest["trading_days"]) == (NEWEST, 6)


def test_price_history_from_a_database_before_the_rename(db):
    now = lookups.get_price_history()
    with duckdb.connect(db) as con:
        con.execute("ALTER TABLE gold_daily RENAME COLUMN close TO gold_close")
    assert lookups.get_price_history() == now


@pytest.mark.parametrize("name, inputs", [
    ("get_forecast", {}), ("get_forecast", {"made_on": "2026-10-01"}), ("get_forecast", {"made_on": str(SETTLED[-1][0])}), ("get_track_record", {}),
    ("get_track_record", {"show": "live"}), ("find_forecasts", {"limit": 10}), ("find_forecasts", {"kind": "newest", "limit": 10}),
    ("get_monitoring", {}), ("get_monitoring", {"checked_on": "2026-12-21"}), ("get_price_history", {}), *[
        ("get_project_facts", {"topic": topic}) for topic in lookups.facts()["topics"]]])
def test_silver_in_the_database_changes_no_answer(db, tmp_path, monkeypatch, name, inputs):
    """The new format of the database, with another commodity's rows between gold's."""
    alone = LOOKUPS[name](**inputs)
    monkeypatch.setenv("COMMODITY_DB", made_up_db.make(tmp_path / "both.duckdb", silver=True))
    assert LOOKUPS[name](**inputs) == alone


def test_a_missed_day_does_not_count_as_live(db):
    before = lookups.get_track_record()["live"]
    with duckdb.connect(db) as con:
        con.execute("ALTER TABLE prediction_log ADD COLUMN source VARCHAR")
        con.execute("UPDATE prediction_log SET source = CASE WHEN made_on < '2026-12-18' THEN 'backtest' ELSE 'live' END")
    assert lookups.get_track_record()["live"] == before
    with duckdb.connect(db) as con:
        con.execute("UPDATE prediction_log SET source = 'late' WHERE made_on = ?", [SETTLED[-1][0]])
    assert lookups.get_track_record()["live"] == before - 1
    assert lookups.get_forecast(str(SETTLED[-1][0]))["live"] is False


# --- G2: several checks on one day, and what the monitoring says ---

def test_the_last_check_of_a_day_counts(db):
    got = lookups.get_monitoring("2026-12-21")
    assert (got["lgbm_error_percent"], got["alarms"]) == (1.5, ["worse_than_no_change"])
    assert (got["inputs_checked"], got["inputs_drifted"]) == (12, None)      # names were not saved yet


def test_newest_check(db):
    got = lookups.get_monitoring()
    assert (got["checked_on"], got["newest"], got["alarms"]) == (date(2026, 12, 31), True, ["drift"])
    assert (got["drift_percent"], got["inputs_checked"], len(got["inputs_drifted"])) == (56, 9, 5)
    assert "the dollar's daily change" in got["inputs_drifted"]
    assert (got["error_limit_percent"], got["drift_limit_percent"], got["retrain_wait_days"]) == (3, 50, 20)
    assert (got["ranges_scored"], got["ranges_held"], got["range_aim_percent"]) == (2, 1, 80)


def test_retraining(db):
    got = lookups.get_monitoring()
    since, = sql(db, f"SELECT COUNT(*) FROM gold_daily WHERE date > '{made_up_db.LAST_RETRAIN}'")
    assert (got["last_retrain_data_day"], got["days_since_retrain"], got["days_left_to_wait"]) == (
        made_up_db.LAST_RETRAIN, since, 20 - since)
    assert got["last_retrain_result"] == {"outcome": "rejected", "version_in_use": 2, "new_model_average_miss_usd": 27.46,
                                          "old_model_average_miss_usd": 25.5, "no_change_average_miss_usd": 24}


def test_a_retrain_from_before_the_log_does_not_start_the_wait(db):
    with duckdb.connect(db) as con:
        con.execute("DELETE FROM retrain_log")
    got = lookups.get_monitoring()
    assert (got["last_retrain_data_day"], got["last_retrain_result"]["outcome"]) == (made_up_db.LAST_RETRAIN, "rejected")
    assert (got["retrain_wait_started"], got["days_left_to_wait"]) == (False, 0)
    with duckdb.connect(db) as con:         # silver's result is not gold's
        con.execute("DELETE FROM retrain_result WHERE commodity = 'gold'")
    assert lookups.get_monitoring()["last_retrain_data_day"] is None


def test_reasons_and_days_with_one_check(db):
    assert lookups.get_monitoring("2026-12-29")["alarms"] == ["error_too_high", "worse_than_no_change"]
    only_drift = lookups.get_monitoring("2026-12-30")
    assert (only_drift["lgbm_error_percent"], only_drift["error_alarm"], only_drift["alarms"]) == (None, None, ["drift"])
    assert only_drift["inputs_checked"] is None         # the rule changed on that day


# --- G1: when things go wrong ---

@pytest.mark.parametrize("name, inputs, message", [
    ("get_forecast", {"made_on": "2026-11-14"}, "no forecast made on Saturday 14 November 2026. The nearest one was made on 13 November 2026"),
    ("get_forecast", {"made_on": "2027-03-01"}, "looks 5 trading days ahead"),
    ("get_forecast", {"made_on": "2020-01-01"}, "The nearest one was made on 21 September 2026"),
    ("get_track_record", {"start": "2025-01-01", "end": "2025-02-01"}, "No forecast made in that period has a result yet"),
    ("get_monitoring", {"checked_on": "2026-12-26"}, "The nearest one is from 29 December 2026"),
    ("get_monitoring", {"checked_on": "2027-12-26"}, "The newest is from 31 December 2026"),
    ("get_price_history", {"start": "2027-02-01"}, "They run from 21 September 2026 to 1 January 2027")])
def test_no_data_is_a_clear_message(db, name, inputs, message):
    with pytest.raises(NoData, match=message):
        LOOKUPS[name](**inputs)


@pytest.mark.parametrize("name, inputs", [
    ("get_forecast", {"made_on": "13 November"}), ("get_forecast", {"made_on": "2026-02-30"}), ("get_forecast", {"made_on": 20261113}),
    ("get_forecast", {"made_on": "2026-11-13'; DROP TABLE prediction_log; --"}),
    ("get_track_record", {"show": "wins"}), ("get_track_record", {"start": "2026-12-01", "end": "2026-11-01"}),
    ("find_forecasts", {"limit": 11}), ("find_forecasts", {"limit": 0}), ("find_forecasts", {"limit": True}),
    ("find_forecasts", {"model": "gpt"}), ("find_forecasts", {"kind": "best"}),
    ("get_price_history", {"start": "2026-12-02", "end": "2026-12-01"}),
    ("get_project_facts", {"topic": "secrets"}), *[(name, {"commodity": "silver"}) for name in LOOKUPS if name != "get_project_facts"],
    ("get_project_facts", {"topic": "drift", "commodity": "silver"})])
def test_bad_inputs_are_refused(db, name, inputs):
    with pytest.raises(BadInput):
        LOOKUPS[name](**inputs)


def test_older_database_without_the_newer_tables(tmp_path, monkeypatch):
    monkeypatch.setenv("COMMODITY_DB", made_up_db.make(tmp_path / "old.duckdb", checks=False))
    assert lookups.get_forecast()["range"] is None
    assert lookups.get_track_record()["settled_forecasts"] == 70
    with pytest.raises(NoData, match="No daily check"):
        lookups.get_monitoring()
    with duckdb.connect(str(tmp_path / "old.duckdb")) as con:       # checks, but no retraining, ranges or prices
        con.execute("CREATE TABLE monitor_log (checked_on DATE, lgbm_mape DOUBLE, naive_mape DOUBLE, error_alarm BOOLEAN)")
        con.execute("INSERT INTO monitor_log VALUES ('2026-12-21', NULL, NULL, false)")
        con.execute("DROP TABLE gold_daily")
    got = lookups.get_monitoring()
    assert (got["lgbm_error_percent"], got["last_retrain_data_day"], got["ranges_scored"], got["alarms"]) == (None, None, 0, [])
    with duckdb.connect(str(tmp_path / "old.duckdb")) as con:
        con.execute("CREATE TABLE retrain_log (data_day DATE)")
        con.execute("INSERT INTO retrain_log VALUES ('2026-12-21')")
    got = lookups.get_monitoring()          # without the price table, the forecasts give the trading days
    assert (got["days_since_retrain"], got["last_retrain_result"]) == (9, None)
    with pytest.raises(NoData, match="no saved prices"):
        lookups.get_price_history()


def test_empty_tables(tmp_path, monkeypatch):
    path = made_up_db.make(tmp_path / "empty.duckdb")
    monkeypatch.setenv("COMMODITY_DB", path)
    with duckdb.connect(path) as con:
        for table, in con.execute("SELECT table_name FROM duckdb_tables()").fetchall():
            con.execute(f"DELETE FROM {table}")
    for name, lookup in LOOKUPS.items():
        if name != "get_project_facts":
            with pytest.raises(NoData):
                lookup()


def test_nothing_settled_yet(db):
    with duckdb.connect(db) as con:
        con.execute("UPDATE prediction_log SET actual_price = NULL, abs_error = NULL")
    for call in (lookups.get_track_record, lookups.find_forecasts):
        with pytest.raises(NoData):
            call()
    assert lookups.get_forecast()["made_on"] == NEWEST


# --- facts ---

def test_every_fact_can_be_filled():
    for topic in lookups.facts()["topics"]:
        got = lookups.get_project_facts(topic)
        assert "{" not in got["title"] + got["text"] and len(got["text"]) < 450, topic
        assert got["link"] in ("/forecasts", "/track-record", "/monitoring")


def test_facts_come_from_the_settings_and_the_results_file():
    assert "above 3%," in lookups.get_project_facts("error_check")["text"]
    assert "50% or more" in lookups.get_project_facts("drift")["text"]
    assert "4.5% larger" in lookups.get_project_facts("long_run")["text"]
    assert "79.6%" in lookups.get_project_facts("range_test")["text"]


def test_every_input_has_a_name():
    assert set(lookups.facts()["inputs"]) == set(FEATURES) >= set(DRIFT_FEATURES)


def test_results_stay_small_and_carry_units(db):
    for name, lookup in LOOKUPS.items():
        got = lookup(topic="drift") if name == "get_project_facts" else lookup()
        assert got["commodity"] == "gold"
        for key, value in got.items():
            assert not isinstance(value, list) or len(value) <= lookups.MAX_ROWS
            assert not isinstance(value, float) or key.endswith(("_usd", "_percent")), key
