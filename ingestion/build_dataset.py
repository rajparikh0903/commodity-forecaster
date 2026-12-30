import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # project folder

from commodities import arguments
from common import DB_PATH
import duckdb
import pandas as pd

RAW = "data/raw"
DB = DB_PATH
commodity = arguments("Join one commodity's prices with the inputs, and check them.").parse_args().commodity


def load_yf_close(path, name):
    df = pd.read_csv(path, index_col=0, parse_dates=True)
    return pd.to_numeric(df["Close"], errors="coerce").rename(name)


def why_accept(day, move):
    """Why a very big move is taken as real, or None. Both prices come from Yahoo, so this
    catches a wrong price for one of them, not a fault at Yahoo itself."""
    if day.date() in commodity.accepted_moves:
        return "approved by hand"
    if not Path(commodity.check_path).exists():
        return None
    fund = pd.read_csv(commodity.check_path, index_col=0, parse_dates=True)
    if "Close" not in fund:
        return None
    fund_move = pd.to_numeric(fund["Close"], errors="coerce").dropna().pct_change().get(day)
    if fund_move is not None and fund_move * move > 0 and abs(fund_move) >= abs(move) / 2:
        return f"{commodity.check_ticker} moved {fund_move:+.1%}"
    return None


prices = load_yf_close(commodity.raw_path, "close")
usdinr = load_yf_close(f"{RAW}/usdinr.csv", "usd_inr")
macro = pd.read_csv(f"{RAW}/fred.csv", index_col=0, parse_dates=True)
cpi = macro.pop("cpi").dropna().shift(45, freq="D")  # take CPI out, shift 45 days
macro = macro.join(cpi, how="outer")                  # keep every date, weekends too
macro = macro.ffill()                                 # fill gaps before joining the prices
df = pd.DataFrame(prices).join(usdinr, how="left").join(macro, how="left")

df = df.sort_index()
df = df[df["close"].notna()]   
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
if (df["close"] <= 0).any():
    problems.append(f"{commodity.name} price <= 0")
if not df["usd_inr"].between(30, 120).all():
    problems.append("USD/INR outside 30-120")
recent = df.tail(10)                                   # only the newest 10 days
moves = recent["close"].pct_change()
for row in recent.index[moves.abs() > commodity.max_daily_move]:
    day, move = recent.loc[row, "date"], moves[row]
    reason = why_accept(day, move)
    if reason:
        print(f"{commodity.name} moved {move:+.1%} on {day.date()}: accepted, {reason}")
    else:
        problems.append(f"{commodity.name} moved >{commodity.max_daily_move:.0%} in a day on {day.date()} ({move:+.1%}), and "
                        f"{commodity.check_ticker} does not confirm it. If it is real, add the day to accepted_moves")
if problems:
    raise ValueError("Data checks failed: " + "; ".join(problems))
print("All data checks passed ✅")


con = duckdb.connect(DB)
con.execute(f"CREATE OR REPLACE TABLE {commodity.daily_table} AS SELECT * FROM df")
print("\nRows, first date, last date:",
      con.execute(f"SELECT COUNT(*), MIN(date), MAX(date) FROM {commodity.daily_table}").fetchone())
con.close()
