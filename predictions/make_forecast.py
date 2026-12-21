import duckdb 
import mlflow
mlflow.set_tracking_uri("sqlite:///mlflow.db")
FEATURES = ["ret_1d", "ret_5d", "ret_20d", "inr_chg", "dollar_chg", "yield_chg",
            "real_yield_chg", "real_yield", "vol_20d", "ma_gap", "dollar_5d", "ry_5d"]

model = mlflow.lightgbm.load_model("models:/gold_5d@champion")

con = duckdb.connect("data/duckdb/commodities.duckdb")
# grab the newest day only 
today = con.execute("SELECT * FROM gold_features ORDER BY date DESC LIMIT 1").df()

price = today["gold_close"].iloc[0]
lgbm_pred = price * (1 + model.predict(today[FEATURES])[0])

for name, pred in [("naive", price), ("lgbm", lgbm_pred)]:
    con.execute("INSERT OR REPLACE INTO prediction_log VALUES (?, ?, 5, ?, ?, NULL, NULL)",
                [today["date"].iloc[0], name, price, pred])
con.close()
print(f"{today['date'].iloc[0].date()}  price ${price:.2f}  naive ${price:.2f}  lgbm ${lgbm_pred:.2f}")