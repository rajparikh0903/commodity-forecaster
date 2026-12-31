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
from api.db import has_table, query, rows_of
from common import HORIZON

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


def choose(name):
    """The commodity asked for, or the first public one. Trials can be read, but are not listed."""
    known = db.commodities()
    public = [c for c in known if c["active"] and not c["trial"]]
    found = [c for c in known if c["name"] == name] if name else public or known
    if not found:
        valid = ", ".join(c["name"] for c in known if not c["trial"])
        raise HTTPException(404, f"no commodity with this name, use one of: {valid}")
    return found[0]


def age_of(commodity):
    """How old the newest forecast is. One that no longer runs is always out of date."""
    last = query(f"SELECT MAX(made_on) AS last FROM {rows_of('prediction_log', commodity['name'])}")[0]["last"]
    days = None if last is None else (date.today() - last).days
    return {"last_forecast": last, "days_old": days,
            "stale": days is None or days > STALE_AFTER_DAYS or not commodity["active"]}


def newest_range(commodity, made_on):
    """The price range saved with this day's forecast, or None if there is none."""
    if not has_table("forecast_range"):
        return None
    rows = query(f"""
        SELECT model, level, low, high FROM {rows_of("forecast_range", commodity)}
        WHERE made_on = ? AND low IS NOT NULL
    """, [made_on])
    return rows[0] if rows else None


@app.get("/", include_in_schema=False)
def home():
    return RedirectResponse("/docs")


@app.get("/health")
def health():
    """The state of the public commodity whose forecast is oldest, and one entry for each commodity."""
    ages = {c["name"]: {**age_of(c), "trial": c["trial"], "active": c["active"]} for c in db.commodities()}
    public = [a for a in ages.values() if a["active"] and not a["trial"]]
    oldest = max(public, key=lambda a: float("inf") if a["days_old"] is None else a["days_old"],
                 default={"last_forecast": None, "days_old": None, "stale": True})
    return {"status": "stale" if oldest["stale"] else "ok", "last_forecast": oldest["last_forecast"],
            "days_old": oldest["days_old"], "commodities": ages}


@app.get("/commodities")
def commodities(trial: bool = False):
    """The commodities that can be asked for. `trial=true` also lists the ones still being tried out."""
    return [c for c in db.commodities() if trial or not c["trial"]]


@app.get("/forecast")
def forecast(commodity: str | None = None):
    """The newest forecast, from each model. main_model names the one to show first."""
    chosen = choose(commodity)
    log = rows_of("prediction_log", chosen["name"])
    rows = query(f"""
        SELECT made_on, model, base_price, pred_price FROM {log}
        WHERE made_on = (SELECT MAX(made_on) FROM {log})
    """)
    if not rows:
        raise HTTPException(404, "no forecast yet")
    age = age_of(chosen)
    return {
        "commodity": chosen["name"],
        "made_on": rows[0]["made_on"],
        "horizon_trading_days": HORIZON,
        "base_price": rows[0]["base_price"],
        "predictions": {r["model"]: r["pred_price"] for r in rows},
        "range": newest_range(chosen["name"], rows[0]["made_on"]),
        **{k: chosen[k] for k in ("main_model", "unit", "currency", "trial")},
        "days_old": age["days_old"], "stale": age["stale"],
    }


@app.get("/history")
def history(limit: int = Query(60, ge=1, le=1000),
            model: Literal["naive", "lgbm", "ensemble"] | None = None,
            commodity: str | None = None):
    """Past forecasts of one commodity, newest first. actual_price stays empty until it is known.

    source is 'live', 'late' or 'backtest', and empty in a database from before it was saved.
    """
    name = choose(commodity)["name"]
    source = "source" if db.has_column("prediction_log", "source") else "NULL AS source"
    where, params = ("WHERE model = ?", [model]) if model else ("", [])
    return query(f"""
        SELECT made_on, model, base_price, pred_price, actual_price, abs_error, {source}
        FROM {rows_of("prediction_log", name)} {where}
        ORDER BY made_on DESC, model
        LIMIT ?
    """, params + [limit])


@app.get("/monitoring")
def monitoring(commodity: str | None = None):
    """Daily error and drift checks, the last retrain, and how often the price range held."""
    name = choose(commodity)["name"]
    empty = {"lgbm_mape": None, "naive_mape": None, "error_alarm": None,
             "drift_share": None, "drift_alarm": None}
    errors, drifts = db.error_checks(name), db.drift_checks(name)
    return {
        "checks": [{"checked_on": day, **empty, **errors.get(day, {}), **drifts.get(day, {})}
                   for day in sorted(errors.keys() | drifts.keys())],
        "last_retrain": db.last_retrain(name),
        "earlier_retrain": db.earlier_retrain(name),     # from before the wait was counted
        "range": db.range_results(name),
    }
