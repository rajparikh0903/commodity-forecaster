import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # project folder

from commodities import arguments
from common import DB_PATH, FEATURES, HORIZON, TARGET, VOL_TARGET
import duckdb 
import numpy as np

commodity = arguments("Work out the clues for one commodity.").parse_args().commodity
con = duckdb.connect(DB_PATH, read_only=True)
df = con.execute(f"SELECT * FROM {commodity.daily_table} ORDER BY date").df()

con.close()

df["ret_1d"]  = df["close"].pct_change()        # today's % move
df["ret_5d"]  = df["close"].pct_change(5)       # last week's move
df["ret_20d"] = df["close"].pct_change(20)      # last month's move
df["inr_chg"]    = df["usd_inr"].pct_change()
df["dollar_chg"] = df["dollar_index"].pct_change()
df["yield_chg"]  = df["us_10y_yield"].diff()          # change in % points
df["real_yield_chg"] = df["real_yield_10y"].diff()


df["real_yield"] = df["real_yield_10y"]                                # level, not just change
df["vol_20d"]    = df["ret_1d"].rolling(20).std()                      # how jumpy the price is lately
df["ma_gap"]     = df["close"] / df["close"].rolling(50).mean() - 1  # above/below 50-day average
df["dollar_5d"]  = df["dollar_index"].pct_change(5)
df["ry_5d"]      = df["real_yield_10y"].diff(5)


df["target"] = df["ret_1d"].shift(-1)
df[TARGET] = df["close"].pct_change(HORIZON).shift(-HORIZON)   # % move over next HORIZON days

# clues and answer for the volatility model, which sets the width of the price range
move = np.log(df["close"]).diff()


def log_vol(days):
    """Log of the typical daily move over the last `days` days."""
    return np.log(np.sqrt((move ** 2).rolling(days).mean()) + 1e-4)


df["log_vol_1d"]     = np.log(move.abs() + 1e-3)
df["log_vol_5d"]     = log_vol(5)
df["log_vol_20d"]    = log_vol(20)
df["log_vol_60d"]    = log_vol(60)
df["dollar_5d_size"] = df["dollar_5d"].abs()
df[VOL_TARGET] = log_vol(HORIZON).shift(-HORIZON)    # over the next HORIZON days

df = df.dropna(subset=FEATURES)
print(df[["date", "ret_1d", "real_yield_chg", "target"]].tail())
print(df.shape)

con = duckdb.connect(DB_PATH)
con.execute(f"CREATE OR REPLACE TABLE {commodity.features_table} AS SELECT * FROM df")
con.close()
print(f"saved {commodity.features_table}")

