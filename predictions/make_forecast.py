import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # project folder

from common import DB_PATH, FEATURES, HORIZON, MODEL_NAME, TRACKING_URI
import duckdb 
import mlflow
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
con.close()
print(f"{today['date'].iloc[0].date()}  price ${price:.2f}  naive ${price:.2f}  lgbm ${lgbm_pred:.2f}")