import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # project folder

from commodities import arguments
from common import DB_PATH, FEATURES, TARGET, TRACKING_URI
from training.splits import train_before
import os
import duckdb
import joblib
import lightgbm as lgb

import mlflow, mlflow.lightgbm
commodity = arguments("Test LightGBM on past years, then train and register it.").parse_args().commodity
mlflow.set_tracking_uri(TRACKING_URI)
mlflow.set_experiment(commodity.model_name)

# 1. Load features
con = duckdb.connect(DB_PATH, read_only=True)
df = con.execute(f"SELECT * FROM {commodity.features_table} ORDER BY date").df()
con.close()
df = df.dropna(subset=[TARGET])

def make_model():
    return lgb.LGBMRegressor(n_estimators=200, learning_rate=0.03,
                             num_leaves=15, verbose=-1)

def mae(te, pred_ret):
    true = te["close"] * (1 + te[TARGET])
    pred = te["close"] * (1 + pred_ret)
    return (true - pred).abs().mean()

# 2. One split: train before 2024, test 2024 onward
train = train_before(df, "2024-01-01")
test  = df[df["date"] >= "2024-01-01"].copy()

model = make_model().fit(train[FEATURES], train[TARGET])
test["pred_ret"] = model.predict(test[FEATURES])

lgbm_mae  = mae(test, test["pred_ret"])
naive_mae = mae(test, 0)
direction = ((test["pred_ret"] > 0) == (test[TARGET] > 0)).mean() * 100
print(f"LightGBM MAE: ${lgbm_mae:.2f}")
print(f"Naive    MAE: ${naive_mae:.2f}")
print(f"Direction accuracy: {direction:.1f}%")

# a lazy fake forecaster who says "up" every single week,
print(f"Always-up accuracy: {(test[TARGET] > 0).mean()*100:.1f}%")

# 3. Which clues the model used most
print("\nFeature importance:")
for name, imp in sorted(zip(FEATURES, model.feature_importances_), key=lambda x: -x[1]):
    print(f"  {name:16s} {imp}")

# 4. Walk-forward: test each year using only the past
print("\nWalk-forward by year:")
wins = 0
for year in range(2020, 2026):
    tr = train_before(df, f"{year}-01-01")
    te = df[(df["date"] >= f"{year}-01-01") & (df["date"] < f"{year+1}-01-01")]
    m = make_model().fit(tr[FEATURES], tr[TARGET])
    l, n = mae(te, m.predict(te[FEATURES])), mae(te, 0)
    wins += l < n
    print(f"  {year}: LightGBM ${l:.2f}  Naive ${n:.2f}  {'WIN' if l < n else 'lose'}")
print(f"Wins: {wins}/6")

# 5. Final model: train on ALL rows (testing is done above), then save it
final_model = make_model().fit(df[FEATURES], df[TARGET])
os.makedirs("models", exist_ok=True)
joblib.dump(final_model, f"models/lgbm_{commodity.model_name}.pkl")

with mlflow.start_run(run_name="lgbm_v2"):
    mlflow.log_params(final_model.get_params())
    mlflow.log_param("features", ",".join(FEATURES))
    mlflow.log_metrics({"mae": lgbm_mae, "naive_mae": naive_mae,
                        "direction_acc": direction, "walk_forward_wins": wins})
    mlflow.lightgbm.log_model(final_model, name="model",
                              registered_model_name=commodity.model_name)
print(f"saved + logged model (trained on {len(df)} rows)")

