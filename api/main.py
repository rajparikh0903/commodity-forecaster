"""Read-only API over the forecast database, with an assistant that answers questions about it.

Run from the project folder:  uvicorn api.main:app
"""
import os
from datetime import date
from typing import Literal

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse

from api import db
from api.assistant import routes
from api.db import has_table, query
from common import COMMODITY, HORIZON

STALE_AFTER_DAYS = 5   # covers a long weekend with a holiday

app = FastAPI(title="Commodity Forecaster API")
app.include_router(routes.router)


class DashboardAccess:
    """Pages on the allowed addresses may read everything, and send questions to one address only."""

    def __init__(self, app, origins):
        self.read = CORSMiddleware(app, allow_origins=origins, allow_methods=["GET"])
        self.ask = CORSMiddleware(app, allow_origins=origins, allow_methods=["POST"], allow_headers=["content-type"])

    async def __call__(self, scope, receive, send):
        chosen = self.ask if scope.get("path") == routes.ASK else self.read
        await chosen(scope, receive, send)


def allow_dashboard(app, addresses):
    """Let web pages on these addresses (separated by commas) read the API. Empty means none."""
    origins = [a.strip().rstrip("/") for a in addresses.split(",") if a.strip()]
    app.add_middleware(DashboardAccess, origins=origins)


allow_dashboard(app, os.getenv("ALLOWED_ORIGINS", ""))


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


@app.get("/monitoring")
def monitoring():
    """Daily error and drift checks, the last retrain, and how often the price range held."""
    empty = {"lgbm_mape": None, "naive_mape": None, "error_alarm": None,
             "drift_share": None, "drift_alarm": None}
    errors, drifts = db.error_checks(), db.drift_checks()
    return {
        "checks": [{"checked_on": day, **empty, **errors.get(day, {}), **drifts.get(day, {})}
                   for day in sorted(errors.keys() | drifts.keys())],
        "last_retrain": db.last_retrain(),
        "range": db.range_results(),
    }
