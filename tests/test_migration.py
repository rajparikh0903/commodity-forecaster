"""The change of the database, its undo, and the trial run on a copy. TEST DATA only."""
import subprocess
import sys
import zipfile
from pathlib import Path

import duckdb
import pytest

from commodities import active
from predictions import create_log
from predictions.create_log import NEW, OLD, columns, prepare, save_copy, undo

ROOT = Path(__file__).resolve().parents[1]
FORECASTS = [("2026-12-16", "naive", 5, 100.0, 100.0, 104.0, 4.0), ("2026-12-17", "lgbm", 5, 0.1 + 0.2, 103.0, 104.0, 1.0),
             ("2026-12-18", "naive", 5, 110.0, 110.0, None, None), ("2026-12-18", "lgbm", 5, 110.0, 112.0, None, None)]
INSERTS = {      # the way the code from before the change writes them
    "prediction_log": "INSERT OR REPLACE INTO prediction_log VALUES (?, ?, ?, ?, ?, ?, ?)",
    "forecast_range": "INSERT OR REPLACE INTO forecast_range VALUES (?, 'ensemble', 'live', 1, 2, 3, 0.8, 1, 3, NULL, NULL)",
    "retrain_log": "INSERT INTO retrain_log VALUES (?)",
    "monitor_log": "INSERT INTO monitor_log VALUES (?, 1.5, 2.5, false)",
    "drift_log": "INSERT INTO drift_log VALUES (?, 0.25, true)"}


def fill(con, tables=tuple(OLD)):
    for table in tables:
        con.execute(f"CREATE TABLE {table} ({OLD[table]})")
        rows = FORECASTS if table == "prediction_log" else [["2026-12-21"], ["2026-12-20"], ["2026-12-22"]]     # not in order of date
        con.executemany(INSERTS[table], rows)


@pytest.fixture
def con():
    with duckdb.connect() as con:
        fill(con)
        yield con


def rows(con, table):
    return con.execute(f"SELECT * FROM {table} ORDER BY rowid").fetchall()


def test_every_row_is_kept_and_belongs_to_gold(con):
    before = {t: rows(con, t) for t in OLD}
    assert prepare(con, active()) == list(NEW)
    for table, old in before.items():
        assert [r[1:1 + len(old[0])] for r in rows(con, table)] == old
        assert {r[0] for r in rows(con, table)} == {"gold"}
    assert con.execute("SELECT made_on::VARCHAR, model, source, model_version FROM prediction_log").fetchall() == [
        ("2026-12-16", "naive", "backtest", None), ("2026-12-17", "lgbm", "backtest", None),
        ("2026-12-18", "naive", "live", None), ("2026-12-18", "lgbm", "live", None)]


def test_a_second_run_changes_nothing(con):
    prepare(con, active())
    before = {t: rows(con, t) for t in [*NEW, "commodities"]}
    assert prepare(con, active()) == []
    assert {t: rows(con, t) for t in before} == before


def test_two_commodities_on_the_same_day_are_both_kept(con):
    prepare(con, active())
    con.execute("INSERT OR REPLACE INTO prediction_log (commodity, made_on, model, base_price) VALUES ('silver', '2026-12-18', 'lgbm', 41)")
    assert con.execute("SELECT base_price FROM prediction_log WHERE made_on = '2026-12-18' AND model = 'lgbm' ORDER BY commodity").fetchall() == [
        (110,), (41,)]
    with pytest.raises(duckdb.ConstraintException):
        con.execute("INSERT INTO prediction_log (commodity, made_on, model) VALUES ('silver', '2026-12-18', 'lgbm')")


@pytest.mark.parametrize("tables", [(), ("prediction_log",), ("prediction_log", "monitor_log")])
def test_missing_tables_are_created(tables):
    with duckdb.connect() as con:
        fill(con, tables)
        assert prepare(con, active()) == list(tables)
        assert all(columns(con, t)[0] == "commodity" for t in NEW)


def test_a_table_that_loses_a_row_stops_everything(con, monkeypatch):
    before = {t: rows(con, t) for t in OLD}
    real = create_log.count
    monkeypatch.setattr(create_log, "count", lambda con, table, *where: real(con, table, *where) - (table == "rebuilt" and "drift_share" in columns(con, "rebuilt")))
    with pytest.raises(RuntimeError, match="drift_log: 3 rows before, 2 after"):
        prepare(con, active())
    assert {t: rows(con, t) for t in OLD} == before          # also the tables that were already done


def test_undo(con, tmp_path):
    before = {t: (columns(con, t), rows(con, t)) for t in OLD}
    prepare(con, active())
    con.execute("INSERT INTO prediction_log (commodity, made_on, model, horizon, base_price, pred_price, source, model_version) VALUES "
                "('gold', '2026-12-21', 'lgbm', 5, 120, 121, 'live', 4), ('silver', '2026-12-21', 'lgbm', 5, 41, 42, 'live', 1)")
    con.execute("INSERT INTO monitor_log VALUES ('silver', '2026-12-21', 6, 5, true)")

    save_copy(con, str(tmp_path / "copy.duckdb"))
    undo(con)

    after = {t: (columns(con, t), rows(con, t)) for t in OLD}
    assert [str(v) for v in after["prediction_log"][1].pop()] == ["2026-12-21", "lgbm", "5", "120.0", "121.0", "None", "None"]
    assert after == before                                    # the old format exactly, plus gold's new forecast
    assert columns(con, "commodities") == []
    con.execute(INSERTS["prediction_log"], FORECASTS[-1])     # the old code can write again, and its key works
    assert len(rows(con, "prediction_log")) == 5
    with duckdb.connect(str(tmp_path / "copy.duckdb")) as copy:
        assert copy.execute("SELECT commodity, model_version FROM prediction_log WHERE made_on = '2026-12-21' ORDER BY 1").fetchall() == [
            ("gold", 4), ("silver", 1)]
        assert copy.execute("SELECT lgbm_mape FROM monitor_log WHERE commodity = 'silver'").fetchall() == [(6,)]
    prepare(con, active())                                    # and it can be changed again
    assert len(rows(con, "prediction_log")) == 5


def test_a_commodity_taken_off_the_list_becomes_inactive(con):
    gold = active()[0]
    prepare(con, [gold, type(gold)(**{**vars(gold), "name": "silver", "display_name": "Silver", "trial": True})])
    assert con.execute("SELECT name, position, trial, active FROM commodities ORDER BY position").fetchall() == [
        ("gold", 0, False, True), ("silver", 1, True, True)]
    prepare(con, [gold])
    assert con.execute("SELECT name, trial, active FROM commodities ORDER BY name").fetchall() == [("gold", False, True), ("silver", True, False)]


def try_migration(archive):
    return subprocess.run([sys.executable, "scripts/try_migration.py", str(archive)], cwd=ROOT, capture_output=True, text=True)


def test_the_trial_run_on_a_copy(tmp_path):
    db, archive = tmp_path / "commodities.duckdb", tmp_path / "state.zip"
    with duckdb.connect(str(db)) as con:
        fill(con)
        con.execute("CREATE TABLE gold_daily AS SELECT DATE '2026-12-18' AS date, 5 AS gold_close")
    with zipfile.ZipFile(archive, "w") as z:
        z.write(db, "data/duckdb/commodities.duckdb")
    before = archive.read_bytes()

    result = try_migration(archive)

    assert result.returncode == 0, result.stderr
    assert "prediction_log: 4 rows before, 4 after" in result.stdout and "2 backtest, 2 live" in result.stdout
    assert "All rows matched" in result.stdout and archive.read_bytes() == before

    with duckdb.connect(str(db)) as con:
        prepare(con, active())
    with zipfile.ZipFile(archive, "w") as z:
        z.write(db, "data/duckdb/commodities.duckdb")
    assert "nothing to try" in try_migration(archive).stderr


def test_the_trial_run_reports_a_problem(monkeypatch):
    from scripts import try_migration as trial
    def careless(con, commodities):
        prepare(con, commodities)
        con.execute("UPDATE prediction_log SET pred_price = 1 WHERE made_on = '2026-12-16'")
    monkeypatch.setattr(trial, "prepare", careless)
    with duckdb.connect() as con:
        fill(con)
        assert "prediction_log does not hold the same rows after the change" in trial.try_it(con)
