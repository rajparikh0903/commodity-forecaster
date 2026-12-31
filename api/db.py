"""Read-only access to the forecast database, shared by the routes and the assistant."""
import os
import re

import duckdb
from fastapi import HTTPException

from api import cloud
from commodities import active, load
from common import DB_PATH

FIRST = active()[0].name     # the default, and the only one in older databases


def database():
    """Path of the database file. New data in the cloud gets a new path."""
    if cloud.configured():
        path = cloud.db_path()
        if path is None:
            raise HTTPException(503, "could not fetch the data, try again shortly")
        return path
    return os.getenv("COMMODITY_DB", DB_PATH)


def version():
    """Changes whenever the data does."""
    path = database()
    try:
        return path, os.stat(path).st_mtime_ns
    except OSError:
        return path, None


def query(sql, params=()):
    """Run one read-only query and return the rows as dictionaries."""
    path = database()
    try:
        con = duckdb.connect(path, read_only=True)
    except duckdb.Error:
        # missing file, or the daily run is writing to it right now
        raise HTTPException(503, "database not available, try again shortly")
    try:
        cur = con.execute(sql, list(params))
        names = [c[0] for c in cur.description]
        return [dict(zip(names, row)) for row in cur.fetchall()]
    except duckdb.CatalogException:
        raise HTTPException(503, "database has no data yet")
    finally:
        con.close()


def has_table(name):
    """An older database does not have every table until its next daily run."""
    return bool(query("SELECT 1 FROM duckdb_tables() WHERE table_name = ?", [name]))


def has_column(table, column):
    return bool(query("SELECT 1 FROM duckdb_columns() WHERE table_name = ? AND column_name = ?", [table, column]))


def price_column(table):
    """'close', or 'gold_close' in a database that the daily run has not rebuilt since the rename."""
    return "gold_close" if has_column(table, "gold_close") else "close"


def commodities():
    """Every commodity in the database, in order. The daily run copies them from the config files.

    A database from before that holds only the first commodity.
    """
    fields = ("name", "display_name", "unit", "currency", "main_model", "trial", "active")
    if has_table("commodities"):
        return query(f"SELECT {', '.join(fields)} FROM commodities ORDER BY position, name")
    first = load(FIRST)
    return [{**{f: getattr(first, f) for f in fields[:-1]}, "active": True}]


def rows_of(table, commodity):
    """One commodity's rows in a log, to use after FROM. `saved` is the order in which they were written.

    A log without a commodity column is from before the change, so all of it is the first commodity's.
    """
    if not re.fullmatch("[a-z0-9_]+", commodity):
        raise ValueError(f"{commodity!r} is not a commodity")
    only = f"commodity = '{commodity}'" if has_column(table, "commodity") else commodity == FIRST
    return f"(SELECT *, rowid AS saved FROM {table} WHERE {only})"


def daily_checks(table, columns, commodity):
    """One row per day from a check's log, by day. The log can hold several, so the last one counts."""
    if not has_table(table):
        return {}
    rows = query(f"""
        SELECT checked_on, {columns} FROM {rows_of(table, commodity)}
        WHERE checked_on IS NOT NULL
        QUALIFY ROW_NUMBER() OVER (PARTITION BY checked_on ORDER BY saved DESC) = 1
    """)
    return {row["checked_on"]: row for row in rows}


def error_checks(commodity):
    return daily_checks("monitor_log", "lgbm_mape, naive_mape, error_alarm", commodity)


def drift_checks(commodity):
    return daily_checks("drift_log", "drift_share, drift_alarm", commodity)


def last_retrain(commodity):
    """Newest day in the data at the last retrain, or None."""
    if not has_table("retrain_log"):
        return None
    return query(f"SELECT MAX(data_day) AS day FROM {rows_of('retrain_log', commodity)}")[0]["day"]


def earlier_retrain(commodity):
    """Newest day in the data at a retrain from before retrain_log was kept, or None.

    Only used while retrain_log is empty. The wait between retrains does not count from it.
    """
    if last_retrain(commodity) is not None or not has_table("retrain_result"):
        return None
    return query("SELECT MAX(data_day) AS day FROM retrain_result WHERE commodity = ?", [commodity])[0]["day"]


def range_results(commodity):
    """How many price ranges have a result, and how many of them held."""
    if not has_table("forecast_range"):
        return {"scored": 0, "inside": 0}
    return query("SELECT COUNT(inside) AS scored, COUNT(*) FILTER (inside) AS inside "
                 f"FROM {rows_of('forecast_range', commodity)}")[0]
