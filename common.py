"""Names and settings shared by every script, so each one is written only once."""

COMMODITY = "gold"
HORIZON = 5                              # trading days ahead
MODEL_NAME = f"{COMMODITY}_{HORIZON}d"   # MLflow model and experiment name
TARGET = f"target_{HORIZON}d"

FEATURES = [
    "ret_1d", "ret_5d", "ret_20d", "inr_chg", "dollar_chg", "yield_chg",
    "real_yield_chg", "real_yield", "vol_20d", "ma_gap", "dollar_5d", "ry_5d",
]

DB_PATH = "data/duckdb/commodities.duckdb"
TRACKING_URI = "sqlite:///mlflow.db"
