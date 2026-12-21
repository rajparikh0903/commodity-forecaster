import os
import shutil
import pandas as pd
import yfinance as yf

PATH = "data/raw/usdinr.csv"   # relative: run from the project root
TICKER = "INR=X"


def load_existing(path):
    """Load the saved CSV. Returns None if it's missing or unreadable."""
    if not os.path.exists(path):
        return None
    try:
        df = pd.read_csv(path, index_col=0)
        df.index = pd.to_datetime(df.index, errors="coerce")
        bad = df.index.isna().sum()
        if bad:
            print(f"Skipping {bad} rows with unreadable dates")
        df = df[df.index.notna()]
        if df.index.tz is not None:
            df.index = df.index.tz_localize(None)
        df = df.apply(pd.to_numeric, errors="coerce").dropna(how="all")
        return df if not df.empty else None
    except Exception as e:
        print(f"Could not read {path} ({e}); re-downloading full history")
        return None


old = load_existing(PATH)
start = (old.index.max() - pd.Timedelta(days=5)).strftime("%Y-%m-%d") if old is not None else "2000-01-01"

new = yf.download(TICKER, start=start, auto_adjust=False, progress=False)

if new is not None and not new.empty:
    if isinstance(new.columns, pd.MultiIndex):
        new.columns = new.columns.get_level_values(0)
    if new.index.tz is not None:
        new.index = new.index.tz_localize(None)
    new = new.dropna(subset=["Close"])
    # Fix 8: drop today's half-finished bar (keep only fully closed days)
    today = pd.Timestamp.now(tz="America/New_York").normalize().tz_localize(None)
    new = new[new.index < today]

if new is None or new.empty:
    print("No new data downloaded; file left unchanged")
else:
    usdinr = pd.concat([old, new]) if old is not None else new
    usdinr = usdinr[~usdinr.index.duplicated(keep="last")].sort_index()
    usdinr.index.name = "Date"

    os.makedirs(os.path.dirname(PATH), exist_ok=True)
    if os.path.exists(PATH):
        shutil.copy(PATH, PATH + ".bak")      # keep the previous version
    usdinr.to_csv(PATH + ".tmp")
    os.replace(PATH + ".tmp", PATH)           # swap in only after a full write
    print(f"Downloaded {len(new)} rows, total now {len(usdinr)}, last date {usdinr.index.max().date()}")