import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # project folder

from commodities import arguments
from common import DB_PATH, FEATURES, HORIZON, TRACKING_URI, VOL_FEATURES
from training.ensemble import champion_version, load_model, range_width
import duckdb 
import mlflow
import numpy as np
import yaml

commodity = arguments("Save today's forecasts and the price range.").parse_args().commodity
mlflow.set_tracking_uri(TRACKING_URI)

champion = champion_version(commodity.model_name)
model = mlflow.lightgbm.load_model(f"models:/{commodity.model_name}@champion")

SAVE = """INSERT OR REPLACE INTO prediction_log
          (commodity, made_on, model, horizon, base_price, pred_price, source, model_version) VALUES (?, ?, ?, ?, ?, ?, 'live', ?)"""

con = duckdb.connect(DB_PATH)
# grab the newest day only 
today = con.execute(f"SELECT * FROM {commodity.features_table} ORDER BY date DESC LIMIT 1").df()

price = today["close"].iloc[0]
lgbm_pred = price * (1 + model.predict(today[FEATURES])[0])

for name, pred, version in [("naive", price, None), ("lgbm", lgbm_pred, int(champion.version))]:
    con.execute(SAVE, [commodity.name, today["date"].iloc[0], name, HORIZON, price, pred, version])
print(f"{today['date'].iloc[0].date()}  price ${price:.2f}  naive ${price:.2f}  lgbm ${lgbm_pred:.2f}")

# The ensemble runs next to LightGBM: saved and scored, but not the main forecast
ensemble = champion_version(commodity.ensemble_name)
if ensemble is None or champion_version(commodity.volatility_name) is None:
    con.close()
    print(f"no ensemble yet, run training/train_ensemble.py --commodity {commodity.name}")
    sys.exit()

with open("configs/settings.yaml") as f:
    cfg = yaml.safe_load(f)["ensemble"]
made_on, level = today["date"].iloc[0], cfg["range_level"]
ens_pred = float(price * (1 + load_model(commodity.ensemble_name).predict(today[FEATURES])[0]))
vol = float(np.exp(load_model(commodity.volatility_name).predict(today[VOL_FEATURES])[0]))

# recent errors whose answer is known today, each divided by that day's predicted volatility
errors = con.execute(f"""
    WITH prices AS (
        SELECT date, LEAD(close, {HORIZON}) OVER (ORDER BY date) / close AS moved
        FROM {commodity.daily_table}
    )
    SELECT ABS(p.moved - r.pred_price / r.base_price) / r.pred_vol
    FROM forecast_range r JOIN prices p ON r.made_on = p.date
    WHERE r.commodity = ? AND r.model = 'ensemble' AND r.made_on < ? AND p.moved IS NOT NULL
    ORDER BY r.made_on DESC LIMIT ?""", [commodity.name, made_on, cfg["calibration_days"]]).fetchnumpy()
errors = next(iter(errors.values()))
if len(errors) < cfg["calibration_days"]:
    con.close()
    raise RuntimeError(f"only {len(errors)} past forecasts, the range needs "
                       f"{cfg['calibration_days']}. Run training/train_ensemble.py --commodity {commodity.name} --force")
half = float(price * range_width(errors, vol, level))
low, high = ens_pred - half, ens_pred + half

con.execute(SAVE, [commodity.name, made_on, "ensemble", HORIZON, price, ens_pred, int(ensemble.version)])
con.execute("""INSERT OR REPLACE INTO forecast_range
               (commodity, made_on, model, source, base_price, pred_price, pred_vol, level, low, high)
               VALUES (?, ?, 'ensemble', 'live', ?, ?, ?, ?, ?, ?)""",
            [commodity.name, made_on, price, ens_pred, vol, level, low, high])
con.close()
print(f"ensemble ${ens_pred:.2f}  {level:.0%} range ${low:.2f} to ${high:.2f}")
