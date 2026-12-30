"""Save the forecasts for the newest day and the price range, and fill in days that were missed.

    python predictions/make_forecast.py --commodity gold

A missed day is one of the last 10 trading days without any forecast, for example because the daily
run failed. It is marked 'late', and a model is used for it only if everything it learned from was
known on that day. Late forecasts have no price range and do not count for the ensemble's trial.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # project folder

import duckdb
import mlflow
import mlflow.lightgbm
import numpy as np
import yaml

from commodities import arguments
from common import DB_PATH, FEATURES, HORIZON, TRACKING_URI, VOL_FEATURES
from training.ensemble import champion_version, load_model, range_width

LOOK_BACK = 10       # trading days


def save(con, commodity, made_on, model, price, pred, source, version):
    con.execute("""INSERT OR REPLACE INTO prediction_log
                   (commodity, made_on, model, horizon, base_price, pred_price, source, model_version) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                [commodity.name, made_on, model, HORIZON, price, pred, source, None if version is None else int(version.version)])


def missed_days(con, commodity, days):
    """Positions of the last days without a forecast. Days before the very first forecast are not missed."""
    made = {day for day, in con.execute("SELECT DISTINCT made_on FROM prediction_log WHERE commodity = ?", [commodity.name]).fetchall()}
    if not made:
        return []
    return [i for i in range(max(0, len(days) - 1 - LOOK_BACK), len(days) - 1) if days[i] > min(made) and days[i] not in made]


def knew_only_the_past(version, days, i):
    """Was every answer this model learned from known on day i? An answer arrives HORIZON days later."""
    train_end = version and version.tags.get("train_end")
    known = [n for n, day in enumerate(days) if str(day) == train_end]
    return bool(known) and known[0] + HORIZON <= i


def fill_missed(con, commodity, df, days, models):
    for i in missed_days(con, commodity, days):
        row = df.iloc[[i]]
        price, used = float(row["close"].iloc[0]), ["naive"]
        save(con, commodity, days[i], "naive", price, price, "late", None)
        for name, (version, model) in models.items():
            if knew_only_the_past(version, days, i):
                save(con, commodity, days[i], name, price, float(price * (1 + model.predict(row[FEATURES])[0])), "late", version)
                used.append(name)
        print(f"{days[i]} was missed, filled in late: {', '.join(used)}")


def past_errors(con, commodity, made_on, number):
    """Recent errors whose answer is known today, each divided by that day's predicted volatility."""
    errors = con.execute(f"""
        WITH prices AS (
            SELECT date, LEAD(close, {HORIZON}) OVER (ORDER BY date) / close AS moved
            FROM {commodity.daily_table}
        )
        SELECT ABS(p.moved - r.pred_price / r.base_price) / r.pred_vol
        FROM forecast_range r JOIN prices p ON r.made_on = p.date
        WHERE r.commodity = ? AND r.model = 'ensemble' AND r.made_on < ? AND p.moved IS NOT NULL
        ORDER BY r.made_on DESC LIMIT ?""", [commodity.name, made_on, number]).fetchnumpy()
    return next(iter(errors.values()))


def main():
    commodity = arguments(__doc__).parse_args().commodity
    with open("configs/settings.yaml") as f:
        cfg = yaml.safe_load(f)["ensemble"]
    mlflow.set_tracking_uri(TRACKING_URI)
    champion, ensemble = champion_version(commodity.model_name), champion_version(commodity.ensemble_name)
    if champion is None:
        raise SystemExit(f"no model yet, run training/challenger.py --commodity {commodity.name}")
    models = {"lgbm": (champion, mlflow.lightgbm.load_model(f"models:/{commodity.model_name}@champion"))}
    if ensemble and champion_version(commodity.volatility_name):
        models["ensemble"] = (ensemble, load_model(commodity.ensemble_name))

    con = duckdb.connect(DB_PATH)
    df = con.execute(f"SELECT * FROM {commodity.features_table} ORDER BY date").df()
    days = [day.date() for day in df["date"]]
    fill_missed(con, commodity, df, days, models)

    today = df.tail(1)
    made_on, price = days[-1], float(today["close"].iloc[0])
    preds = {"naive": price} | {name: float(price * (1 + model.predict(today[FEATURES])[0])) for name, (_, model) in models.items()}
    for name in ("naive", "lgbm"):
        save(con, commodity, made_on, name, price, preds[name], "live", models.get(name, (None,))[0])
    print(f"{made_on}  price ${price:.2f}  naive ${price:.2f}  lgbm ${preds['lgbm']:.2f}")

    # The ensemble runs next to LightGBM: saved and scored, but not the main forecast
    if "ensemble" not in models:
        con.close()
        print(f"no ensemble yet, run training/train_ensemble.py --commodity {commodity.name}")
        return
    pred, level = preds["ensemble"], cfg["range_level"]
    vol = float(np.exp(load_model(commodity.volatility_name).predict(today[VOL_FEATURES])[0]))
    errors = past_errors(con, commodity, made_on, cfg["calibration_days"])
    if len(errors) < cfg["calibration_days"]:
        con.close()
        raise RuntimeError(f"only {len(errors)} past forecasts, the range needs {cfg['calibration_days']}. "
                           f"Run training/train_ensemble.py --commodity {commodity.name} --force")
    half = float(price * range_width(errors, vol, level))
    low, high = pred - half, pred + half

    save(con, commodity, made_on, "ensemble", price, pred, "live", ensemble)
    con.execute("""INSERT OR REPLACE INTO forecast_range
                   (commodity, made_on, model, source, base_price, pred_price, pred_vol, level, low, high)
                   VALUES (?, ?, 'ensemble', 'live', ?, ?, ?, ?, ?, ?)""",
                [commodity.name, made_on, price, pred, vol, level, low, high])
    con.close()
    print(f"ensemble ${pred:.2f}  {level:.0%} range ${low:.2f} to ${high:.2f}")


if __name__ == "__main__":
    main()
