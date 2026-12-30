"""Read-only access to the forecast database, shared by the routes and the assistant."""
import os

import duckdb
from fastapi import HTTPException

from api import cloud
from common import DB_PATH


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


def price_column(table):
    """'close', or 'gold_close' in a database that the daily run has not rebuilt since the rename."""
    names = query("SELECT column_name FROM duckdb_columns() WHERE table_name = ?", [table])
    return "gold_close" if {"column_name": "gold_close"} in names else "close"


def daily_checks(table, columns):
    """One row per day from a check's log, by day. The log can hold several, so the last one counts."""
    if not has_table(table):
        return {}
    rows = query(f"""
        SELECT checked_on, {columns} FROM {table}
        WHERE checked_on IS NOT NULL
        QUALIFY ROW_NUMBER() OVER (PARTITION BY checked_on ORDER BY rowid DESC) = 1
    """)
    return {row["checked_on"]: row for row in rows}


def error_checks():
    return daily_checks("monitor_log", "lgbm_mape, naive_mape, error_alarm")


def drift_checks():
    return daily_checks("drift_log", "drift_share, drift_alarm")


def last_retrain():
    """Newest day in the data at the last retrain, or None."""
    return query("SELECT MAX(data_day) AS day FROM retrain_log")[0]["day"] if has_table("retrain_log") else None


def range_results():
    """How many price ranges have a result, and how many of them held."""
    if not has_table("forecast_range"):
        return {"scored": 0, "inside": 0}
    return query("SELECT COUNT(inside) AS scored, COUNT(*) FILTER (inside) AS inside FROM forecast_range")[0]
