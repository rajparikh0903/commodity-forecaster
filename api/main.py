"""Read-only API over the forecast database.

Run from the project folder:  uvicorn api.main:app
"""
import os
from datetime import date
from typing import Literal

import duckdb
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse

from api import cloud
from common import COMMODITY, DB_PATH, HORIZON

STALE_AFTER_DAYS = 5   # covers a long weekend with a holiday

app = FastAPI(title="Commodity Forecaster API")


def allow_dashboard(app, addresses):
    """Let web pages on these addresses (separated by commas) read the API. Empty means none."""
    origins = [a.strip().rstrip("/") for a in addresses.split(",") if a.strip()]
    app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["GET"])


allow_dashboard(app, os.getenv("ALLOWED_ORIGINS", ""))


def query(sql, params=()):
    """Run one read-only query and return the rows as dictionaries."""
    if cloud.configured():
        path = cloud.db_path()
        if path is None:
            raise HTTPException(503, "could not fetch the data, try again shortly")
    else:
        path = os.getenv("COMMODITY_DB", DB_PATH)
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


def newest_range(made_on):
    """The price range saved with this day's forecast, or None if there is none."""
    if not has_table("forecast_range"):
        return None
    rows = query("""
        SELECT model, level, low, high FROM forecast_range
        WHERE made_on = ? AND low IS NOT NULL
    """, [made_on])
    return rows[0] if rows else None


@app.get("/", include_in_schema=False)
def home():
    return RedirectResponse("/docs")


@app.get("/health")
def health():
    row = query("SELECT MAX(made_on) AS last FROM prediction_log")[0]
    last = row["last"]
    age = None if last is None else (date.today() - last).days
    fresh = age is not None and age <= STALE_AFTER_DAYS
    return {"status": "ok" if fresh else "stale",
            "last_forecast": last, "days_old": age}


@app.get("/forecast")
def forecast():
    """The newest forecast, from each model. LightGBM is the main one."""
    rows = query("""
        SELECT made_on, model, base_price, pred_price
        FROM prediction_log
        WHERE made_on = (SELECT MAX(made_on) FROM prediction_log)
    """)
    if not rows:
        raise HTTPException(404, "no forecast yet")
    return {
        "commodity": COMMODITY,
        "made_on": rows[0]["made_on"],
        "horizon_trading_days": HORIZON,
        "base_price": rows[0]["base_price"],
        "predictions": {r["model"]: r["pred_price"] for r in rows},
        "range": newest_range(rows[0]["made_on"]),
    }


@app.get("/history")
def history(limit: int = Query(60, ge=1, le=1000),
            model: Literal["naive", "lgbm", "ensemble"] | None = None):
    """Past forecasts, newest first. actual_price stays empty until it is known."""
    where, params = ("WHERE model = ?", [model]) if model else ("", [])
    return query(f"""
        SELECT made_on, model, base_price, pred_price, actual_price, abs_error
        FROM prediction_log {where}
        ORDER BY made_on DESC, model
        LIMIT ?
    """, params + [limit])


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


@app.get("/monitoring")
def monitoring():
    """Daily error and drift checks, the last retrain, and how often the price range held."""
    empty = {"lgbm_mape": None, "naive_mape": None, "error_alarm": None,
             "drift_share": None, "drift_alarm": None}
    errors = daily_checks("monitor_log", "lgbm_mape, naive_mape, error_alarm")
    drifts = daily_checks("drift_log", "drift_share, drift_alarm")
    days = sorted(errors.keys() | drifts.keys())
    last_retrain = query("SELECT MAX(data_day) AS day FROM retrain_log")[0]["day"] \
        if has_table("retrain_log") else None
    price_range = query("""
        SELECT COUNT(inside) AS scored, COUNT(*) FILTER (inside) AS inside FROM forecast_range
    """)[0] if has_table("forecast_range") else {"scored": 0, "inside": 0}
    return {
        "checks": [{"checked_on": day, **empty, **errors.get(day, {}), **drifts.get(day, {})}
                   for day in days],
        "last_retrain": last_retrain,
        "range": price_range,
    }
