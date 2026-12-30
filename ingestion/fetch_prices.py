"""Download one commodity's prices from Yahoo Finance.

    python ingestion/fetch_prices.py --commodity gold

When a newest price moved more than the commodity's max_daily_move, the fund that follows it is
downloaded too. build_dataset.py uses it to tell a real move from a wrong price.
"""
import os
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # project folder

import pandas as pd
import yfinance as yf

from commodities import arguments

AGAIN_DAYS = 20      # downloaded again each time, so a price that Yahoo corrects is corrected here too
CHECKED_ROWS = 10    # as in build_dataset.py


def download(ticker, start):
    """Fully closed US days only: today's price can still change."""
    df = yf.download(ticker, start=start.strftime("%Y-%m-%d"), auto_adjust=False,
                     progress=False, multi_level_index=False)
    today = pd.Timestamp.now(tz="America/New_York").normalize().tz_localize(None)
    return df[df.index < today] if len(df) else df


def save(df, path):
    """Write to a temp file, then swap it in one step."""
    df.to_csv(path + ".tmp")
    os.replace(path + ".tmp", path)


def main():
    commodity = arguments(__doc__).parse_args().commodity
    path = commodity.raw_path

    # full history the first time, else only the last days
    old = pd.read_csv(path, index_col=0, parse_dates=True) if os.path.exists(path) else None
    start = pd.Timestamp("2000-01-01") if old is None else old.index.max() - pd.Timedelta(days=AGAIN_DAYS)
    new = download(commodity.ticker, start)
    if new.empty:        # stop before touching the CSV
        raise ValueError(f"No data downloaded for {commodity.ticker} from {start.date()}")

    # merge old + new, the newest copy wins on overlapping dates
    df = new if old is None else pd.concat([old, new])
    df = df[~df.index.duplicated(keep="last")].sort_index()
    save(df, path)
    print(f"{commodity.name}: {len(df)} rows, last date {df.index.max().date()}")

    # a very big move needs a second opinion
    close = pd.to_numeric(df["Close"], errors="coerce").dropna().tail(CHECKED_ROWS + 1)
    big = close.index[close.pct_change().abs() > commodity.max_daily_move]
    Path(commodity.check_path).unlink(missing_ok=True)       # never judge by an older download
    if len(big):
        fund = download(commodity.check_ticker, big.min() - pd.Timedelta(days=AGAIN_DAYS))
        save(fund, commodity.check_path)
        print(f"{commodity.name} moved a lot on {[str(day.date()) for day in big]}, so {commodity.check_ticker} was downloaded too")


if __name__ == "__main__":
    main()
