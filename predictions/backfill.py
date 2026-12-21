raise SystemExit("backfill already done. Running it again would wipe prediction_log.")

import duckdb, lightgbm as lgb

FEATURES = ["ret_1d", "ret_5d", "ret_20d", "inr_chg", "dollar_chg", "yield_chg",
            "real_yield_chg", "real_yield", "vol_20d", "ma_gap", "dollar_5d", "ry_5d"]
START = "2026-09-01"

con = duckdb.connect("data/duckdb/commodities.duckdb")
df = con.execute("SELECT * FROM gold_features ORDER BY date").df()

# 1. Train only on days before START (no peeking)
train = df[df["date"] < START].dropna(subset=["target_5d"])
model = lgb.LGBMRegressor(n_estimators=200, learning_rate=0.03,
                          num_leaves=15, verbose=-1).fit(train[FEATURES], train["target_5d"])

# 2. Predict every day from START onward, all at once
days = df[df["date"] >= START].copy()
days["lgbm"] = days["gold_close"] * (1 + model.predict(days[FEATURES]))

# 3. Clear old rows and save both models' forecasts
con.execute("DELETE FROM prediction_log")
for _, row in days.iterrows():
    for name, pred in [("naive", row["gold_close"]), ("lgbm", row["lgbm"])]:
        con.execute("INSERT INTO prediction_log VALUES (?, ?, 5, ?, ?, NULL, NULL)",
                    [row["date"], name, row["gold_close"], pred])
con.close()
print(f"backfilled {len(days)} days")