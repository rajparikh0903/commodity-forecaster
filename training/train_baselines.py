import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # project folder

from common import DB_PATH, HORIZON as H, MODEL_NAME, TRACKING_URI
import duckdb, mlflow, numpy as np
from statsmodels.tsa.arima.model import ARIMA

SPLIT = "2024-01-01"

mlflow.set_tracking_uri(TRACKING_URI)
mlflow.set_experiment(MODEL_NAME)

con = duckdb.connect(DB_PATH, read_only=True)
df = con.execute("SELECT date, gold_close FROM gold_daily ORDER BY date").df()
con.close()

y = df["gold_close"].reset_index(drop=True)
n = int((df["date"] < SPLIT).sum())
origins = range(n, len(y) - H)                 # days whose answer is already known
true = y.values[[t + H for t in origins]]

# parameters are learned before 2024, then applied to the whole series
full = ARIMA(y[:n], order=(1, 1, 1)).fit().apply(y)

preds = {
    "naive": y.values[n:len(y) - H],           # price in 5 days = price today
    "arima": np.array([full.predict(start=t + 1, end=t + H, dynamic=True).iloc[-1]
                       for t in origins]),     # uses data up to day t only
}

for name, pred in preds.items():
    err = true - pred
    metrics = {"mae": np.abs(err).mean(),
               "rmse": np.sqrt((err ** 2).mean()),
               "mape": (np.abs(err) / true).mean() * 100}
    with mlflow.start_run(run_name=name):
        mlflow.log_params({"model": name, "horizon": H, "test_start": SPLIT})
        mlflow.log_metrics(metrics)
    print(name, {k: round(float(v), 2) for k, v in metrics.items()})