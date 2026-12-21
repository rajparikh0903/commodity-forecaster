import duckdb
import mlflow

FEATURES = ["ret_1d", "ret_5d", "ret_20d", "inr_chg", "dollar_chg", "yield_chg",
            "real_yield_chg", "real_yield", "vol_20d", "ma_gap", "dollar_5d", "ry_5d"]
START, END = "2026-12-10", "2026-12-17"

mlflow.set_tracking_uri("sqlite:///mlflow.db")
model = mlflow.lightgbm.load_model("models:/gold_5d/1")    # version 1

con = duckdb.connect("data/duckdb/commodities.duckdb")
days = con.execute("SELECT * FROM gold_features WHERE date BETWEEN ? AND ? ORDER BY date",
                   [START, END]).df()
days["lgbm"] = days["gold_close"] * (1 + model.predict(days[FEATURES]))

count = "SELECT COUNT(*) FROM prediction_log"
before = con.execute(count).fetchone()[0]

for _, row in days.iterrows():
    for name, pred in [("naive", row["gold_close"]), ("lgbm", row["lgbm"])]:
        # OR IGNORE: a day that already has a forecast is left as it is
        con.execute("INSERT OR IGNORE INTO prediction_log VALUES (?, ?, 5, ?, ?, NULL, NULL)",
                    [row["date"], name, row["gold_close"], pred])

print(f"added {con.execute(count).fetchone()[0] - before} rows")
con.close()