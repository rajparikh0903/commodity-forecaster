import os
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # project folder

import pandas as pd
import yfinance as yf

from commodities import arguments

commodity = arguments("Download one commodity's prices.").parse_args().commodity
PATH, TICKER = commodity.raw_path, commodity.ticker

# 1. Decide where to start: full history first time, else last date minus 5 days
if os.path.exists(PATH):
    old = pd.read_csv(PATH, index_col=0, parse_dates=True)
    start = (old.index.max() - pd.Timedelta(days=5)).strftime("%Y-%m-%d")
else:
    old = None
    start = "2000-01-01"

# 2. Download
new = yf.download(TICKER, start=start, auto_adjust=False,
                  progress=False, multi_level_index=False)

# Safety 1: Yahoo sent nothing, so stop before touching the CSV
if new.empty:
    raise ValueError(f"No data downloaded for {TICKER} from {start}")

# Fix 8: drop today's half-finished bar (keep only fully closed US days)
today = pd.Timestamp.now(tz="America/New_York").normalize().tz_localize(None)
new = new[new.index < today]

# 3. Merge old + new, newest copy wins on overlapping dates
df = new if old is None else pd.concat([old, new])
df = df[~df.index.duplicated(keep="last")].sort_index()

# Safety 2: write to a temp file, then swap it in one step
tmp = PATH + ".tmp"
df.to_csv(tmp)
os.replace(tmp, PATH)

print(f"{commodity.name}: {len(df)} rows, last date {df.index.max().date()}")