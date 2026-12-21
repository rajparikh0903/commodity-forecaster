"""Read-only API over the forecast database.

Run from the project folder:  uvicorn api.main:app
"""
import os
from datetime import date
from typing import Literal

import duckdb
from fastapi import FastAPI, HTTPException, Query

from common import COMMODITY, DB_PATH, HORIZON

STALE_AFTER_DAYS = 5   # covers a long weekend with a holiday

app = FastAPI(title="Commodity Forecaster API")


def query(sql, params=()):
    """Run one read-only query and return the rows as dictionaries."""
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
    """The newest forecast, from each model."""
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
    }


@app.get("/history")
def history(limit: int = Query(60, ge=1, le=1000),
            model: Literal["naive", "lgbm"] | None = None):
    """Past forecasts, newest first. actual_price stays empty until it is known."""
    where, params = ("WHERE model = ?", [model]) if model else ("", [])
    return query(f"""
        SELECT made_on, model, base_price, pred_price, actual_price, abs_error
        FROM prediction_log {where}
        ORDER BY made_on DESC, model
        LIMIT ?
    """, params + [limit])
