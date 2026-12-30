"""Train the ensemble and volatility models when they are missing or out of date.

    python training/train_ensemble.py --commodity gold            # only if needed (daily run)
    python training/train_ensemble.py --commodity gold --force    # always
"""
import sys
import time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # project folder

import duckdb
import mlflow
import numpy as np
import pandas as pd
import sklearn
import yaml

from commodities import arguments
from common import DB_PATH, FEATURES, HORIZON, TARGET, TRACKING_URI, VOL_FEATURES, VOL_TARGET
from training.ensemble import (champion_version, make_price_model,
                               make_volatility_model, save_model)


def needs_training(commodity, max_age_days, rows_needed):
    """The reason to train now, or None."""
    for name in (commodity.ensemble_name, commodity.volatility_name):
        version = champion_version(name)
        if version is None:
            return f"{name} does not exist yet"
        age = (time.time() - version.creation_timestamp / 1000) / 86400
        if age > max_age_days:
            return f"{name} is {age:.0f} days old"
        if version.tags.get("sklearn") != sklearn.__version__:
            return f"{name} was saved by another scikit-learn version"
    con = duckdb.connect(DB_PATH, read_only=True)
    rows = con.execute("SELECT COUNT(*) FROM forecast_range WHERE commodity = ?", [commodity.name]).fetchone()[0]
    con.close()
    if rows < rows_needed:
        return f"the range needs {rows_needed} past forecasts, found {rows}"
    return None


def fit(train):
    """Both models, using only rows whose answer is already known."""
    price = train.dropna(subset=[TARGET])
    vol = train.dropna(subset=[*VOL_FEATURES, VOL_TARGET])
    return (make_price_model().fit(price[FEATURES], price[TARGET]),
            make_volatility_model().fit(vol[VOL_FEATURES], vol[VOL_TARGET]))


def walk_forward(df, days):
    """Forecasts for the last `days` rows, each month made by models trained before it."""
    done = []
    for _, month in df.iloc[-days:].groupby(df["date"].dt.to_period("M")):
        # the last HORIZON rows before the month have answers from inside it
        price_model, vol_model = fit(df.iloc[:month.index[0] - HORIZON])
        done.append(pd.DataFrame({
            "date": month["date"], "close": month["close"], TARGET: month[TARGET],
            "pred_return": price_model.predict(month[FEATURES]),
            "pred_vol": np.exp(vol_model.predict(month[VOL_FEATURES]))}))
    return pd.concat(done)


def main():
    parser = arguments(__doc__)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    commodity = args.commodity
    with open("configs/settings.yaml") as f:
        cfg = yaml.safe_load(f)["ensemble"]
    mlflow.set_tracking_uri(TRACKING_URI)
    mlflow.set_experiment(commodity.model_name)

    days = cfg["calibration_days"] + HORIZON     # the newest answers are not known yet
    reason = ("forced" if args.force
              else needs_training(commodity, cfg["retrain_after_days"], days))
    if reason is None:
        print("ensemble is up to date")
        return
    print(f"training the ensemble: {reason}")

    con = duckdb.connect(DB_PATH, read_only=True)
    df = con.execute(f"SELECT * FROM {commodity.features_table} ORDER BY date").df()
    con.close()

    # past forecasts, needed to set the width of the range. The newest day is left
    # out because make_forecast.py saves the real forecast for it.
    past = walk_forward(df.iloc[:-1], days)
    past["pred_price"] = past["close"] * (1 + past["pred_return"])
    known = past.dropna(subset=[TARGET])
    true = known["close"] * (1 + known[TARGET])
    metrics = {"mae": float((true - known["pred_price"]).abs().mean()),
               "naive_mae": float((true - known["close"]).abs().mean())}

    price_model, vol_model = fit(df)
    tags = {"train_end": str(df.dropna(subset=[TARGET])["date"].max().date()),
            "sklearn": sklearn.__version__}
    with mlflow.start_run(run_name="ensemble"):
        mlflow.log_params({"reason": reason, **tags})
        mlflow.log_metrics(metrics)
        versions = [save_model(price_model, commodity.ensemble_name, tags),
                    save_model(vol_model, commodity.volatility_name, tags)]

    con = duckdb.connect(DB_PATH)
    # OR IGNORE: a forecast that was really made on its day is never replaced
    con.execute("""
        INSERT OR IGNORE INTO forecast_range
            (commodity, made_on, model, source, base_price, pred_price, pred_vol)
        SELECT ?, date, 'ensemble', 'backtest', close, pred_price, pred_vol FROM past""", [commodity.name])
    con.close()
    print({k: round(v, 2) for k, v in metrics.items()},
          f"over the last {len(known)} scored days")
    print(f"saved {commodity.ensemble_name} version {versions[0]}, {commodity.volatility_name} version {versions[1]}")


if __name__ == "__main__":
    main()
