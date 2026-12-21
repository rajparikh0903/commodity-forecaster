import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # project folder

from common import DB_PATH
import duckdb
import pandas as pd

RAW = "data/raw"
DB = DB_PATH


def load_yf_close(path, name):
    df = pd.read_csv(path, index_col=0, parse_dates=True)
    return pd.to_numeric(df["Close"], errors="coerce").rename(name)


gold = load_yf_close(f"{RAW}/gold.csv", "gold_close")
usdinr = load_yf_close(f"{RAW}/usdinr.csv", "usd_inr")
macro = pd.read_csv(f"{RAW}/fred.csv", index_col=0, parse_dates=True)
cpi = macro.pop("cpi").dropna().shift(45, freq="D")  # take CPI out, shift 45 days
macro = macro.join(cpi, how="outer")                  # keep every date, weekends too
macro = macro.ffill()                                 # fill gaps before joining gold
df = pd.DataFrame(gold).join(usdinr, how="left").join(macro, how="left")

df = df.sort_index()
df = df[df["gold_close"].notna()]   
df = df.ffill()       
if df.tail(5).isna().any().any():
    raise ValueError(f"Missing values in latest rows:\n{df.tail(5)}")
              
df = df.dropna()   # keep only days where every column has a value
df.index.name = "date"
df = df.reset_index()

print(df.tail())
print("\nMissing values per column:\n", df.isna().sum())

# --- Data checks: stop the run if anything looks wrong ---
problems = []
if df.isna().sum().sum() > 0:
    problems.append("missing values found")
if df["date"].duplicated().any():
    problems.append("duplicate dates found")
if not df["date"].is_monotonic_increasing:
    problems.append("dates not in order")
if (df["gold_close"] <= 0).any():
    problems.append("gold price <= 0")
if not df["usd_inr"].between(30, 120).all():
    problems.append("USD/INR outside 30-120")
recent = df.tail(10)                                   # only the newest 10 days
big_jumps = recent["gold_close"].pct_change().abs() > 0.10
if big_jumps.any():
    problems.append(f"gold moved >10% in a day on {recent.loc[big_jumps, 'date'].tolist()}")
if problems:
    raise ValueError("Data checks failed: " + "; ".join(problems))
print("All data checks passed ✅")


con = duckdb.connect(DB)
con.execute("CREATE OR REPLACE TABLE gold_daily AS SELECT * FROM df")
print("\nRows, first date, last date:",
      con.execute("SELECT COUNT(*), MIN(date), MAX(date) FROM gold_daily").fetchone())
con.close()
