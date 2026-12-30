"""The frozen database that the question set runs on, always the same.

The forecasts are the dated copy that is already public in frontend/src/data/savedHistory.ts.
Everything about checks, retraining and price ranges is TEST DATA: invented, not real results.
"""
import os
import re
from datetime import date
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[2]
TODAY = date(2026, 12, 30)
ROW = re.compile(r'\["(20\d\d-\d\d-\d\d)", ([\d.]+), ([\d.]+), (null|[\d.]+), (null|[\d.]+)\]')


def saved_history():
    text = (ROOT / "frontend" / "src" / "data" / "savedHistory.ts").read_text(encoding="utf-8")
    number = lambda value: None if value == "null" else float(value)
    return [(m[1], *(number(m[i]) for i in range(2, 6))) for m in ROW.finditer(text)]


def make(path):
    history = saved_history()
    with duckdb.connect(str(path)) as con:
        con.execute("""CREATE TABLE prediction_log (made_on DATE, model VARCHAR, horizon INTEGER, base_price DOUBLE,
                       pred_price DOUBLE, actual_price DOUBLE, abs_error DOUBLE, PRIMARY KEY (made_on, model))""")
        for day, close, lgbm, ensemble, actual in history:
            con.executemany("INSERT INTO prediction_log VALUES (?, ?, 5, ?, ?, ?, ?)", [
                [day, model, close, guess, actual, None if actual is None else abs(guess - actual)]
                for model, guess in [("naive", close), ("lgbm", lgbm), ("ensemble", ensemble)] if guess is not None])
        con.execute("CREATE TABLE gold_daily (date TIMESTAMP, gold_close DOUBLE)")
        con.executemany("INSERT INTO gold_daily VALUES (?, ?)", [[day, close] for day, close, *_ in history])

        # --- TEST DATA from here on ---
        con.execute("CREATE TABLE monitor_log (checked_on DATE, lgbm_mape DOUBLE, naive_mape DOUBLE, error_alarm BOOLEAN)")
        con.executemany("INSERT INTO monitor_log VALUES (?, ?, ?, ?)", [
            ["2026-12-21", 2.9, 1.9, True], ["2026-12-21", 1.62, 1.2, True], ["2026-12-22", 1.41, 1.9, False],
            ["2026-12-23", 1.35, 2.1, False], ["2026-12-24", 1.33, 2.2, False], ["2026-12-28", 1.32, 2.3, False],
            ["2026-12-29", 1.31, 2.39, False], ["2026-12-30", 1.3, 2.41, False]])
        con.execute("CREATE TABLE drift_log (checked_on DATE, drift_share DOUBLE, drift_alarm BOOLEAN)")
        con.executemany("INSERT INTO drift_log VALUES (?, ?, ?)", [
            ["2026-12-21", 3 / 12, False], ["2026-12-22", 4 / 12, False], ["2026-12-23", 5 / 12, False], ["2026-12-24", 5 / 12, False],
            ["2026-12-28", 6 / 12, True], ["2026-12-29", 7 / 12, True], ["2026-12-30", 6 / 9, True]])
        con.execute("CREATE TABLE drift_detail (commodity VARCHAR, checked_on DATE, input VARCHAR, drifted BOOLEAN)")
        con.executemany("INSERT INTO drift_detail VALUES ('gold', '2026-12-30', ?, ?)", [
            ["dollar_5d", True], ["dollar_chg", True], ["inr_chg", True], ["real_yield_chg", False], ["ret_1d", True],
            ["ret_20d", True], ["ret_5d", True], ["ry_5d", False], ["yield_chg", False]])
        con.execute("CREATE TABLE retrain_log (data_day DATE)")
        con.execute("INSERT INTO retrain_log VALUES ('2026-12-18')")
        con.execute("""CREATE TABLE retrain_result (run_id VARCHAR, commodity VARCHAR, data_day DATE, outcome VARCHAR,
                       champion_version INTEGER, new_error_usd DOUBLE, old_error_usd DOUBLE, naive_error_usd DOUBLE)""")
        con.execute("INSERT INTO retrain_result VALUES ('test', 'gold', '2026-12-18', 'rejected', 2, 88.1, 84.25, 90.4)")
        con.execute("CREATE TABLE forecast_range (made_on DATE, model VARCHAR, level DOUBLE, low DOUBLE, high DOUBLE, inside BOOLEAN)")
        for i, (day, close, *_) in enumerate(history[-11:]):
            con.execute("INSERT INTO forecast_range VALUES (?, 'ensemble', 0.8, ?, ?, ?)",
                        [day, round(close * 0.97, 2), round(close * 1.03, 2), None if i > 5 else i != 2])
    return str(path)


def use(folder):
    """Make the frozen database and let the assistant read it instead of the live data."""
    path = os.environ["COMMODITY_DB"] = make(Path(folder) / "frozen.duckdb")
    for name in ("HF_TOKEN", "HF_DATASET"):
        os.environ.pop(name, None)
    return path
