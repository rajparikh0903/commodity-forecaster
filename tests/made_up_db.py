"""A small database for the assistant's tests. TEST DATA: every price and check in it is invented.

70 settled forecasts from tests/fixtures/track_record.json, 5 open ones after them, and
a few daily checks. Made between 21 September 2026 and 1 January 2027.
"""
import json
from datetime import date
from pathlib import Path

import duckdb
import pandas as pd

ROWS = json.loads((Path(__file__).parent / "fixtures" / "track_record.json").read_text(
    encoding="utf-8"))["cases"]["could be luck"]["forecasts"]
SETTLED = [(date.fromisoformat(day), naive, lgbm, actual) for day, naive, lgbm, actual in ROWS]
OPEN_DAYS = [d.date() for d in pd.bdate_range(SETTLED[-1][0], periods=6)[1:]]
NEWEST = OPEN_DAYS[-1]
LAST_RETRAIN = date(2026, 12, 14)


def make_forecasts(con):
    con.execute("""CREATE TABLE prediction_log (made_on DATE, model VARCHAR, horizon INTEGER, base_price DOUBLE,
                   pred_price DOUBLE, actual_price DOUBLE, abs_error DOUBLE, PRIMARY KEY (made_on, model))""")
    closes = {day: naive for day, naive, _, _ in SETTLED}
    # a forecast's real price is the close 5 trading days later, so the open days' closes are known
    closes |= dict(zip(OPEN_DAYS, [row[3] for row in SETTLED[-5:]]))
    rows = [(day, naive, lgbm, None if day != SETTLED[-1][0] else naive + 1, actual) for day, naive, lgbm, actual in SETTLED]
    rows += [(day, closes[day], closes[day] + 20, closes[day] + 4, None) for day in OPEN_DAYS]
    for day, naive, lgbm, ensemble, actual in rows:
        for model, guess in [("naive", naive), ("lgbm", lgbm), ("ensemble", ensemble)]:
            if guess is not None:
                con.execute("INSERT INTO prediction_log VALUES (?, ?, 5, ?, ?, ?, ?)",
                            [day, model, naive, guess, actual, None if actual is None else abs(guess - actual)])
    con.execute("CREATE TABLE gold_daily (date TIMESTAMP, close DOUBLE)")
    con.executemany("INSERT INTO gold_daily VALUES (?, ?)", list(closes.items()))


def make_checks(con):
    con.execute("CREATE TABLE monitor_log (checked_on DATE, lgbm_mape DOUBLE, naive_mape DOUBLE, error_alarm BOOLEAN)")
    con.executemany("INSERT INTO monitor_log VALUES (?, ?, ?, ?)", [
        ["2026-12-21", 9.0, 1.0, True], ["2026-12-21", 1.5, 1.2, True],      # two on one day: the last one counts
        ["2026-12-29", 3.4, 3.1, True], ["2026-12-31", 1.31, 2.4, False]])
    con.execute("CREATE TABLE drift_log (checked_on DATE, drift_share DOUBLE, drift_alarm BOOLEAN)")
    con.executemany("INSERT INTO drift_log VALUES (?, ?, ?)", [
        ["2026-12-21", 0.25, False], ["2026-12-30", 0.6667, True], ["2026-12-31", 5 / 9, True]])
    con.execute("CREATE TABLE drift_detail (commodity VARCHAR, checked_on DATE, input VARCHAR, drifted BOOLEAN)")
    con.executemany("INSERT INTO drift_detail VALUES (?, '2026-12-31', ?, ?)", [
        ["gold", name, i < 5] for i, name in enumerate(
            ["dollar_5d", "dollar_chg", "inr_chg", "real_yield_chg", "ret_20d", "ret_1d", "ret_5d", "ry_5d", "yield_chg"])]
        + [["silver", "ret_1d", True]])
    con.execute("CREATE TABLE retrain_log (data_day DATE)")
    con.execute("INSERT INTO retrain_log VALUES ('2026-10-01'), (?)", [LAST_RETRAIN])
    con.execute("""CREATE TABLE retrain_result (run_id VARCHAR, commodity VARCHAR, data_day DATE, outcome VARCHAR,
                   champion_version INTEGER, new_error_usd DOUBLE, old_error_usd DOUBLE, naive_error_usd DOUBLE)""")
    con.execute("""INSERT INTO retrain_result VALUES ('a', 'gold', '2026-10-01', 'promoted', 2, 20, 25, 30),
                   ('b', 'gold', ?, 'rejected', 2, 27.456, 25.5, 24), ('c', 'silver', ?, 'promoted', 9, 1, 2, 3)""",
                [LAST_RETRAIN, LAST_RETRAIN])
    con.execute("""CREATE TABLE forecast_range (made_on DATE, model VARCHAR, level DOUBLE, low DOUBLE, high DOUBLE, inside BOOLEAN)""")
    con.executemany("INSERT INTO forecast_range VALUES (?, 'ensemble', 0.8, ?, ?, ?)", [
        [SETTLED[-2][0], None, None, True], [SETTLED[-1][0], 1900.004, 2100.5, False], [NEWEST, 1950, 2050, None]])


def add_silver(con):
    """The new format: logs with a commodity column, and a silver with figures nobody could take for gold's."""
    for (table,) in con.execute("SELECT table_name FROM duckdb_tables() WHERE table_name LIKE '%\\_log' ESCAPE '\\' "
                                "OR table_name = 'forecast_range'").fetchall():
        con.execute(f"CREATE TABLE new_format AS SELECT 'gold' AS commodity, * FROM {table} ORDER BY rowid")
        con.execute(f"DROP TABLE {table}")
        con.execute(f"ALTER TABLE new_format RENAME TO {table}")
        numbers = [n for n, kind in con.execute("SELECT column_name, data_type FROM duckdb_columns() WHERE table_name = ?",
                                                [table]).fetchall() if kind == "DOUBLE"]
        days = [n for n, kind in con.execute("SELECT column_name, data_type FROM duckdb_columns() WHERE table_name = ?",
                                             [table]).fetchall() if kind == "DATE"]
        changes = ["'silver' AS commodity", *(f"{n} / 77 + 1 AS {n}" for n in numbers), *(f"{n} + 1 AS {n}" for n in days)]
        con.execute(f"INSERT INTO {table} SELECT * REPLACE ({', '.join(changes)}) FROM {table}")
    con.execute("CREATE TABLE silver_daily AS SELECT date, close / 77 AS close FROM gold_daily")
    con.execute("""CREATE TABLE commodities (name VARCHAR, display_name VARCHAR, unit VARCHAR, currency VARCHAR,
                   main_model VARCHAR, position INTEGER, trial BOOLEAN, active BOOLEAN)""")
    con.execute("""INSERT INTO commodities VALUES ('silver', 'Silver', 'troy ounce', 'USD', 'naive', 1, true, true),
                   ('gold', 'Gold', 'troy ounce', 'USD', 'lgbm', 0, false, true)""")


def make(path, checks=True, silver=False):
    with duckdb.connect(str(path)) as con:
        make_forecasts(con)
        if checks:
            make_checks(con)
        if silver:
            add_silver(con)
    return str(path)
