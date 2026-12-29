import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # project folder

from common import (DB_PATH, ENSEMBLE_NAME, FEATURES, HORIZON, MODEL_NAME, TRACKING_URI,
                    VOL_FEATURES, VOLATILITY_NAME)
from training.ensemble import champion_version, load_model, range_width
import duckdb 
import mlflow
import numpy as np
import yaml
mlflow.set_tracking_uri(TRACKING_URI)

model = mlflow.lightgbm.load_model(f"models:/{MODEL_NAME}@champion")

con = duckdb.connect(DB_PATH)
# grab the newest day only 
today = con.execute("SELECT * FROM gold_features ORDER BY date DESC LIMIT 1").df()

price = today["gold_close"].iloc[0]
lgbm_pred = price * (1 + model.predict(today[FEATURES])[0])

for name, pred in [("naive", price), ("lgbm", lgbm_pred)]:
    con.execute("INSERT OR REPLACE INTO prediction_log VALUES (?, ?, ?, ?, ?, NULL, NULL)",
                [today["date"].iloc[0], name, HORIZON, price, pred])
print(f"{today['date'].iloc[0].date()}  price ${price:.2f}  naive ${price:.2f}  lgbm ${lgbm_pred:.2f}")

# The ensemble runs next to LightGBM: saved and scored, but not the main forecast
if champion_version(ENSEMBLE_NAME) is None or champion_version(VOLATILITY_NAME) is None:
    con.close()
    print("no ensemble yet, run training/train_ensemble.py")
    sys.exit()

with open("configs/settings.yaml") as f:
    cfg = yaml.safe_load(f)["ensemble"]
made_on, level = today["date"].iloc[0], cfg["range_level"]
ens_pred = float(price * (1 + load_model(ENSEMBLE_NAME).predict(today[FEATURES])[0]))
vol = float(np.exp(load_model(VOLATILITY_NAME).predict(today[VOL_FEATURES])[0]))

# recent errors whose answer is known today, each divided by that day's predicted volatility
errors = con.execute(f"""
    WITH prices AS (
        SELECT date, LEAD(gold_close, {HORIZON}) OVER (ORDER BY date) / gold_close AS moved
        FROM gold_daily
    )
    SELECT ABS(p.moved - r.pred_price / r.base_price) / r.pred_vol
    FROM forecast_range r JOIN prices p ON r.made_on = p.date
    WHERE r.model = 'ensemble' AND r.made_on < ? AND p.moved IS NOT NULL
    ORDER BY r.made_on DESC LIMIT ?""", [made_on, cfg["calibration_days"]]).fetchnumpy()
errors = next(iter(errors.values()))
if len(errors) < cfg["calibration_days"]:
    con.close()
    raise RuntimeError(f"only {len(errors)} past forecasts, the range needs "
                       f"{cfg['calibration_days']}. Run training/train_ensemble.py --force")
half = float(price * range_width(errors, vol, level))
low, high = ens_pred - half, ens_pred + half

con.execute("INSERT OR REPLACE INTO prediction_log VALUES (?, 'ensemble', ?, ?, ?, NULL, NULL)",
            [made_on, HORIZON, price, ens_pred])
con.execute("INSERT OR REPLACE INTO forecast_range VALUES "
            "(?, 'ensemble', 'live', ?, ?, ?, ?, ?, ?, NULL, NULL)",
            [made_on, price, ens_pred, vol, level, low, high])
con.close()
print(f"ensemble ${ens_pred:.2f}  {level:.0%} range ${low:.2f} to ${high:.2f}")
