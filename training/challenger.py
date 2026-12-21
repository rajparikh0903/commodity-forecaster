import duckdb, mlflow, mlflow.lightgbm, lightgbm as lgb, yaml
from mlflow import MlflowClient

FEATURES = ["ret_1d", "ret_5d", "ret_20d", "inr_chg", "dollar_chg", "yield_chg",
            "real_yield_chg", "real_yield", "vol_20d", "ma_gap", "dollar_5d", "ry_5d"]
TARGET, NAME, GAP = "target_5d", "gold_5d", 5

with open("configs/settings.yaml") as f:
    WINDOW = yaml.safe_load(f)["registry"]["compare_window_days"]

mlflow.set_tracking_uri("sqlite:///mlflow.db")
mlflow.set_experiment(NAME)
client = MlflowClient()

con = duckdb.connect("data/duckdb/commodities.duckdb", read_only=True)
df = con.execute("SELECT * FROM gold_features ORDER BY date").df().dropna(subset=[TARGET])
con.close()

recent = df.iloc[-WINDOW:]              # both models are tested here
train = df.iloc[:-(WINDOW + GAP)]       # gap: no training answer reaches the test days
train_end = str(train["date"].max().date())


def mae(pred_return):
    true = recent["gold_close"] * (1 + recent[TARGET])
    pred = recent["gold_close"] * (1 + pred_return)
    return float((true - pred).abs().mean())


challenger = lgb.LGBMRegressor(n_estimators=200, learning_rate=0.03,
                               num_leaves=15, verbose=-1).fit(train[FEATURES], train[TARGET])
chall_mae = mae(challenger.predict(recent[FEATURES]))
naive_mae = mae(0)

champ = client.get_model_version_by_alias(NAME, "champion")
champ_end = champ.tags.get("train_end")
fair = champ_end is not None and champ_end <= train_end   # champion never saw the test days

metrics = {"chall_mae": chall_mae, "naive_mae": naive_mae}
if fair:
    champion = mlflow.lightgbm.load_model(f"models:/{NAME}/{champ.version}")
    metrics["champ_mae"] = mae(champion.predict(recent[FEATURES]))
    promote = chall_mae < metrics["champ_mae"] and chall_mae < naive_mae
    outcome = "promoted" if promote else "rejected"
else:
    promote = True                      # one-time reset, see the note below
    outcome = "reset"

with mlflow.start_run(run_name="challenger"):   # every attempt is logged
    mlflow.log_params({"train_end": train_end, "window": WINDOW,
                       "champion_version": champ.version})
    mlflow.log_metrics(metrics)
    mlflow.set_tag("outcome", outcome)
    if promote:
        info = mlflow.lightgbm.log_model(challenger, name="model",
                                         registered_model_name=NAME)

if promote:
    version = info.registered_model_version
    client.set_model_version_tag(NAME, version, "train_end", train_end)
    client.set_registered_model_alias(NAME, "champion", version)

print({k: round(v, 2) for k, v in metrics.items()})
print(f"{outcome}: champion is version {version if promote else champ.version}")