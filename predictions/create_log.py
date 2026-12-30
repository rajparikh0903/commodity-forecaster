"""Create the log tables, bring older ones to the current format, and copy the config of each commodity.

    python predictions/create_log.py           # part of the daily run; a second run changes nothing
    python predictions/create_log.py --undo    # back to the format from before there were several commodities

The undo keeps every gold forecast, also the ones made after the change. Everything else that the
old format cannot hold is first copied to a file beside the database.
"""
import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # project folder

import duckdb

from commodities import active
from common import DB_PATH, LIVE_SINCE

ONLY = "gold"        # every row from before the change is gold's

NEW = {
    "prediction_log": """
        commodity     VARCHAR,
        made_on       DATE,     -- day the forecast was made
        model         VARCHAR,  -- 'naive', 'lgbm' or 'ensemble'
        horizon       INTEGER,  -- 5 (trading days ahead)
        base_price    DOUBLE,   -- price on made_on
        pred_price    DOUBLE,   -- the guess
        actual_price  DOUBLE,   -- filled in later
        abs_error     DOUBLE,   -- filled in later
        source        VARCHAR,  -- 'live', 'late' for a missed day, or 'backtest'
        model_version INTEGER,  -- in MLflow; empty for 'naive' and for older rows
        PRIMARY KEY (commodity, made_on, model)""",
    "forecast_range": """
        commodity    VARCHAR,
        made_on      DATE,     -- day the forecast was made
        model        VARCHAR,  -- 'ensemble'
        source       VARCHAR,  -- 'live', or 'backtest' for days filled in by train_ensemble.py
        base_price   DOUBLE,   -- price on made_on
        pred_price   DOUBLE,   -- the guess, middle of the range
        pred_vol     DOUBLE,   -- how jumpy the next days should be
        level        DOUBLE,   -- 0.8 = the price should land inside 80% of the time
        low          DOUBLE,   -- the range; empty for 'backtest'
        high         DOUBLE,
        actual_price DOUBLE,   -- filled in later
        inside       BOOLEAN,  -- filled in later
        PRIMARY KEY (commodity, made_on, model)""",
    "retrain_log": """
        commodity    VARCHAR,
        data_day     DATE      -- newest day in the data when a challenger was trained""",
    "monitor_log": """
        commodity    VARCHAR,
        checked_on   DATE,
        lgbm_mape    DOUBLE,   -- average error over the last scored forecasts, in %
        naive_mape   DOUBLE,
        error_alarm  BOOLEAN""",
    "drift_log": """
        commodity    VARCHAR,
        checked_on   DATE,
        drift_share  DOUBLE,   -- share of the checked inputs that drifted
        drift_alarm  BOOLEAN""",
}

# what the old format had, for the undo
OLD = {
    "prediction_log": """made_on DATE, model VARCHAR, horizon INTEGER, base_price DOUBLE, pred_price DOUBLE,
        actual_price DOUBLE, abs_error DOUBLE, PRIMARY KEY (made_on, model)""",
    "forecast_range": """made_on DATE, model VARCHAR, source VARCHAR, base_price DOUBLE, pred_price DOUBLE, pred_vol DOUBLE,
        level DOUBLE, low DOUBLE, high DOUBLE, actual_price DOUBLE, inside BOOLEAN, PRIMARY KEY (made_on, model)""",
    "retrain_log": "data_day DATE",
    "monitor_log": "checked_on DATE, lgbm_mape DOUBLE, naive_mape DOUBLE, error_alarm BOOLEAN",
    "drift_log": "checked_on DATE, drift_share DOUBLE, drift_alarm BOOLEAN",
}

# these had a commodity from the start, so they never change
OTHER = {
    "retrain_result": """
        run_id           VARCHAR PRIMARY KEY,  -- MLflow run, so copying a result twice adds nothing
        commodity        VARCHAR,
        data_day         DATE,     -- newest day in the data when the challenger was trained
        outcome          VARCHAR,  -- 'promoted', 'rejected', 'reset' or 'first'
        champion_version INTEGER,  -- in use afterwards
        new_error_usd    DOUBLE,   -- average miss on the comparison days: the challenger,
        old_error_usd    DOUBLE,   -- the old champion (empty when it could not be tested fairly)
        naive_error_usd  DOUBLE    -- and no change""",
    "drift_detail": """
        commodity VARCHAR, checked_on DATE,
        input     VARCHAR,     -- one row for each input that was checked
        drifted   BOOLEAN,
        PRIMARY KEY (commodity, checked_on, input)""",
    "commodities": """             -- a copy of the config files, for the API
        name         VARCHAR PRIMARY KEY,
        display_name VARCHAR, unit VARCHAR, currency VARCHAR, main_model VARCHAR,
        position     INTEGER,  -- the first one is the API's default
        trial        BOOLEAN,  -- runs every day, but hidden
        active       BOOLEAN   -- false: it no longer runs, and its history stays""",
}


def columns(con, table):
    """Names of the table's columns, in order. Empty when there is no such table."""
    return [name for name, in con.execute(
        "SELECT column_name FROM duckdb_columns() WHERE table_name = ? AND NOT internal ORDER BY column_index", [table]).fetchall()]


def count(con, table, where="true"):
    return con.execute(f"SELECT COUNT(*) FROM {table} WHERE {where}").fetchone()[0]


def rebuild(con, table, definition, values, where="true"):
    """Replace a table by one with another format, and check that no row was lost or changed."""
    kept = [name for name in columns(con, table) if name not in values]
    con.execute(f"CREATE TABLE rebuilt ({definition}\n)")
    kept = [name for name in kept if name in columns(con, "rebuilt")]
    names, picked = ", ".join([*values, *kept]), ", ".join([*values.values(), *kept])
    con.execute(f"INSERT INTO rebuilt ({names}) SELECT {picked} FROM {table} WHERE {where} ORDER BY rowid")
    same = ", ".join(kept)
    lost = con.execute(f"SELECT COUNT(*) FROM (SELECT {same} FROM {table} WHERE {where} EXCEPT ALL SELECT {same} FROM rebuilt)").fetchone()[0]
    if lost or count(con, "rebuilt") != count(con, table, where):
        raise RuntimeError(f"{table}: {count(con, table, where)} rows before, {count(con, 'rebuilt')} after, {lost} changed. Nothing was saved.")
    con.execute(f"DROP TABLE {table}")
    con.execute(f"ALTER TABLE rebuilt RENAME TO {table}")


def change(con):
    """Bring every log to the new format. Returns the names of the tables that needed it."""
    changed = []
    for table, definition in NEW.items():
        have = columns(con, table)
        if have and "commodity" not in have:
            values = {"commodity": f"'{ONLY}'"}
            if table == "prediction_log":
                values["source"] = f"CASE WHEN made_on < DATE '{LIVE_SINCE}' THEN 'backtest' ELSE 'live' END"
            rebuild(con, table, definition, values)
            changed.append(table)
    return changed


def undo(con):
    """Bring every log back to the old format, with gold's rows only."""
    for table, definition in OLD.items():
        if "commodity" in columns(con, table):
            rebuild(con, table, definition, {}, where=f"commodity = '{ONLY}'")
    con.execute("DROP TABLE IF EXISTS commodities")


def save_copy(con, path):
    """Copy the tables in the new format to a file, because the old format cannot hold all of it."""
    con.execute(f"ATTACH '{path}' AS saved")
    for table in [*NEW, "commodities"]:
        if "commodity" in columns(con, table) or table == "commodities" and columns(con, table):
            con.execute(f"CREATE TABLE saved.{table} AS SELECT * FROM {table}")
    con.execute("DETACH saved")


def copy_configs(con, commodities):
    """One row for each commodity. One that is no longer on the list becomes inactive, and is not deleted."""
    con.execute("UPDATE commodities SET active = false")
    for position, c in enumerate(commodities):
        con.execute("""INSERT OR REPLACE INTO commodities
                       (name, display_name, unit, currency, main_model, position, trial, active) VALUES (?, ?, ?, ?, ?, ?, ?, true)""",
                    [c.name, c.display_name, c.unit, c.currency, c.main_model, position, c.trial])


def in_one_step(con, work, *args):
    """Do all of it, or nothing."""
    con.execute("BEGIN")
    try:
        result = work(con, *args)
    except BaseException:
        con.execute("ROLLBACK")
        raise
    con.execute("COMMIT")
    return result


def prepare(con, commodities):
    changed = in_one_step(con, change)
    for table, definition in {**NEW, **OTHER}.items():
        con.execute(f"CREATE TABLE IF NOT EXISTS {table} ({definition}\n)")
    in_one_step(con, copy_configs, commodities)
    return changed


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--undo", action="store_true")
    con = duckdb.connect(DB_PATH)
    if parser.parse_args().undo:
        path = Path(DB_PATH).with_name(f"before-undo-{datetime.now(timezone.utc):%Y-%m-%d-%H%M%S}.duckdb").as_posix()
        save_copy(con, path)
        in_one_step(con, undo)
        print(f"back to the old format. The new format's tables are saved in {path}")
    else:
        for table in prepare(con, active()):
            print(f"{table}: changed to the format with a commodity, {count(con, table)} rows kept")
        print("log tables ready")
    con.close()


if __name__ == "__main__":
    main()
