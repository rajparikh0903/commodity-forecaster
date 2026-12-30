"""Names and settings shared by every script, so each one is written only once."""

COMMODITY = "gold"
HORIZON = 5                              # trading days ahead
MODEL_NAME = f"{COMMODITY}_{HORIZON}d"   # MLflow model and experiment name
TARGET = f"target_{HORIZON}d"
LIVE_SINCE = "2026-12-18"                # forecasts made before this day were filled in afterwards

ENSEMBLE_NAME = f"{MODEL_NAME}_ensemble"        # runs next to the champion
VOLATILITY_NAME = f"{MODEL_NAME}_volatility"    # sets the width of the price range
VOL_TARGET = f"target_vol_{HORIZON}d"

FEATURES = [
    "ret_1d", "ret_5d", "ret_20d", "inr_chg", "dollar_chg", "yield_chg",
    "real_yield_chg", "real_yield", "vol_20d", "ma_gap", "dollar_5d", "ry_5d",
]

# The drift check skips these: they move so slowly that a few recent weeks almost
# always look different from the year before (on 90% of past days or more).
# The models still use them.
SLOW_FEATURES = ["real_yield", "vol_20d", "ma_gap"]
DRIFT_FEATURES = [f for f in FEATURES if f not in SLOW_FEATURES]

VOL_FEATURES = [
    "log_vol_1d", "log_vol_5d", "log_vol_20d", "log_vol_60d",
    "real_yield", "ma_gap", "ret_20d", "dollar_5d_size",
]

DB_PATH = "data/duckdb/commodities.duckdb"
TRACKING_URI = "sqlite:///mlflow.db"
