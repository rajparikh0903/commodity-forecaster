"""Train a new model on the newest data. It takes over only if it beats the model in use and naive.

    python training/challenger.py --commodity gold                 # monitoring/retrain_if_needed.py runs this
    python training/challenger.py --commodity gold --if-missing    # daily run: only when there is no model yet
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # project folder

from commodities import arguments
from common import DB_PATH, FEATURES, HORIZON, TARGET, TRACKING_URI
from training.ensemble import champion_version
import duckdb, mlflow, mlflow.lightgbm, lightgbm as lgb, yaml
from mlflow import MlflowClient

parser = arguments(__doc__)
parser.add_argument("--if-missing", action="store_true")
args = parser.parse_args()
commodity = args.commodity
NAME, GAP = commodity.model_name, HORIZON

with open("configs/settings.yaml") as f:
    WINDOW = yaml.safe_load(f)["registry"]["compare_window_days"]

mlflow.set_tracking_uri(TRACKING_URI)
champ = champion_version(NAME)          # None for a new commodity
if args.if_missing and champ is not None:
    print(f"{NAME} version {champ.version} is in use, no first model needed")
    sys.exit()
mlflow.set_experiment(NAME)
client = MlflowClient()

con = duckdb.connect(DB_PATH, read_only=True)
df = con.execute(f"SELECT * FROM {commodity.features_table} ORDER BY date").df()
data_day = df["date"].max().date()
df = df.dropna(subset=[TARGET])
con.close()

recent = df.iloc[-WINDOW:]              # both models are tested here
train = df.iloc[:-(WINDOW + GAP)]       # gap: no training answer reaches the test days
train_end = str(train["date"].max().date())


def mae(pred_return):
    true = recent["close"] * (1 + recent[TARGET])
    pred = recent["close"] * (1 + pred_return)
    return float((true - pred).abs().mean())


challenger = lgb.LGBMRegressor(n_estimators=200, learning_rate=0.03,
                               num_leaves=15, verbose=-1).fit(train[FEATURES], train[TARGET])
chall_mae = mae(challenger.predict(recent[FEATURES]))
naive_mae = mae(0)

champ_end = champ.tags.get("train_end") if champ else None
fair = champ_end is not None and champ_end <= train_end   # champion never saw the test days

metrics = {"chall_mae": chall_mae, "naive_mae": naive_mae}
if fair:
    champion = mlflow.lightgbm.load_model(f"models:/{NAME}/{champ.version}")
    metrics["champ_mae"] = mae(champion.predict(recent[FEATURES]))
    promote = chall_mae < metrics["champ_mae"] and chall_mae < naive_mae
    outcome = "promoted" if promote else "rejected"
else:
    promote = True                      # there is no model yet, or it cannot be compared fairly
    outcome = "reset" if champ else "first"

with mlflow.start_run(run_name="challenger") as run:   # every attempt is logged
    mlflow.log_params({"train_end": train_end, "window": WINDOW,
                       "champion_version": champ.version if champ else None})
    mlflow.log_metrics(metrics)
    mlflow.set_tag("outcome", outcome)
    if promote:
        info = mlflow.lightgbm.log_model(challenger, name="model",
                                         registered_model_name=NAME)

if promote:
    version = info.registered_model_version
    client.set_model_version_tag(NAME, version, "train_end", train_end)
    client.set_registered_model_alias(NAME, "champion", version)

version = int(version if promote else champ.version)       # in use from now on
con = duckdb.connect(DB_PATH)       # the live API cannot see MLflow, so the result goes here too
con.execute("INSERT INTO retrain_log (commodity, data_day) VALUES (?, ?)",       # starts the wait, even if it lost
            [commodity.name, data_day])
con.execute("""INSERT INTO retrain_result (run_id, commodity, data_day, outcome, champion_version, new_error_usd,
                                           old_error_usd, naive_error_usd) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            [run.info.run_id, commodity.name, data_day, outcome, version,
             chall_mae, metrics.get("champ_mae"), naive_mae])
con.close()

print({k: round(v, 2) for k, v in metrics.items()})
print(f"{outcome}: champion is version {version}")
