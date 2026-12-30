"""Is a commodity ready to be switched on, and which limits does it need?

    python evaluation/check_commodity.py --commodity silver

Needs its file in configs/commodities/ and the other inputs in data/raw/ (usdinr.csv and fred.csv).
It downloads the prices when they are not there yet, and works before the commodity is in
active_commodities. It never writes to the logs, and changes no config: the limits are suggestions.
"""
import subprocess
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # project folder

import duckdb
import numpy as np
import pandas as pd
import yaml
from joblib import Parallel, delayed

from common import DB_PATH, HORIZON, TARGET, VOL_FEATURES, VOL_TARGET
from evaluation.monte_carlo import REDRAWS, redrawn_edges
from evaluation.walk_forward import edge, load_features, make_lgbm, options, walk_forward
from ingestion.fetch_prices import download
from training.ensemble import make_price_model, make_volatility_model, range_width

MOVE_LIMITS = (0.10, 0.15, 0.20, 0.30)
MOVES_SINCE = "2006-01-01"
LONG_GAP = 5            # calendar days; a long weekend is 4
MAX_SHARE = 0.10        # of days that the error alarm may be on


def prepare(commodity):
    """Its prices and inputs, in the project's own database but outside the logs."""
    ready = False
    if Path(DB_PATH).exists():
        with duckdb.connect(DB_PATH, read_only=True) as con:
            ready = con.execute("SELECT COUNT(*) FROM duckdb_tables() WHERE table_name = ?", [commodity.features_table]).fetchone()[0]
    if not ready:
        for script in ("ingestion/fetch_prices.py", "ingestion/build_dataset.py", "features/build_features.py"):
            subprocess.run([sys.executable, script, "--commodity", commodity.name], check=True, stdout=subprocess.DEVNULL)


def read_close(prices):
    return pd.to_numeric(prices["Close"], errors="coerce").dropna() if "Close" in prices else pd.Series(dtype=float)


def big_moves(close, fund, number=10):
    """The biggest daily moves, with the fund's move that day and whether it confirms them."""
    moves = close.pct_change().dropna()
    moves = moves[moves.abs().sort_values(ascending=False).index[:number]]
    table = pd.DataFrame({"move": moves, "fund": fund.pct_change().reindex(moves.index)})
    table["confirmed"] = (table["fund"] * table["move"] > 0) & (table["fund"].abs() >= table["move"].abs() / 2)
    return table


def suggest_move_limit(moves):
    """(limit or None, {limit: days over it}): the lowest one that was passed on one day at most."""
    over = {limit: int((moves.abs() > limit).sum()) for limit in MOVE_LIMITS}
    return next((limit for limit, days in over.items() if days <= 1), None), over


def suggest_error_limit(errors, window):
    """(limit, {limit: share of days over it}) for the average error over `window` forecasts."""
    average = pd.Series(errors).dropna().rolling(window).mean().dropna()
    shares, percent = {}, 0
    while not shares or shares[percent / 100] > MAX_SHARE:
        percent += 1
        shares[percent / 100] = float((average > percent / 100).mean())
    return percent / 100, shares


def compare_widths(moved, pred, vol, level, days):
    """One row per day: did the range in use and a fixed width hold, how wide were they, and their
    score. The score is the full width plus a fine for each miss, so lower is better."""
    miss, rows = np.abs(moved - pred), []
    for t in range(np.flatnonzero(~np.isnan(vol))[0] + days + HORIZON, len(moved)):
        if np.isnan(miss[t]):
            continue
        known = slice(t - HORIZON - days + 1, t - HORIZON + 1)      # answers that were there on day t
        widths = range_width(miss[known] / vol[known], vol[t], level), float(np.quantile(miss[known], level))
        rows.append([value for w in widths for value in (miss[t] <= w, w, 2 * w + 2 / (1 - level) * max(0, miss[t] - w))])
    return pd.DataFrame(rows, columns=["held", "width", "score", "fixed_held", "fixed_width", "fixed_score"], dtype=float)


def verdict(name, suggested, current):
    if suggested is None:
        return f"  {name}: none of the limits fits, so there is no suggestion. The config has {current}"
    return f"  {name}: {suggested:.2f}" + (", as in the config" if np.isclose(suggested, current) else f". The config has {current}")


def main():
    args = options(__doc__).parse_args()
    commodity = args.commodity
    with open("configs/settings.yaml") as f:
        cfg = yaml.safe_load(f)
    prepare(commodity)

    close = read_close(pd.read_csv(commodity.raw_path, index_col=0, parse_dates=True))
    gaps = close.index.to_series().diff().dt.days.dropna()
    gaps = gaps[gaps > LONG_GAP].sort_values(ascending=False)
    print(f"1. Data for {commodity.display_name}, {commodity.ticker}")
    print(f"  {len(close)} days from {close.index[0].date()} to {close.index[-1].date()}")
    print(f"  prices at or below zero: {(close <= 0).sum()}")
    print(f"  gaps longer than {LONG_GAP} days: {len(gaps)}" + "".join(f"\n    {n:.0f} days before {day.date()}" for day, n in gaps.head(5).items()))
    table = big_moves(close, read_close(download(commodity.check_ticker, close.index[0])))
    print(f"  biggest moves, and what {commodity.check_ticker} did on those days:")
    for day, move, fund, confirmed in table.itertuples():
        print(f"    {day.date()}  {move:+7.1%}  " + ("no price" if np.isnan(fund) else f"{fund:+7.1%}  {'confirmed' if confirmed else 'not confirmed'}"))

    df = load_features(commodity)
    year, moved = df["date"].dt.year.to_numpy(), df[TARGET].to_numpy()
    years = range(args.first_year, year.max() + 1)
    with Parallel(n_jobs=args.jobs) as pool:
        lgbm, ensemble, log_vol = pool([delayed(walk_forward)(df, make_lgbm, years), delayed(walk_forward)(df, make_price_model, years),
                                        delayed(walk_forward)(df, make_volatility_model, years, VOL_FEATURES, VOL_TARGET)])
    preds, use = {"lgbm": lgbm, "ensemble": ensemble}, year >= args.first_year
    print(f"\n2. Accuracy: average error against no change, {args.first_year} to {year.max()}. Above 0 is better than no change")
    for name, pred in preds.items():
        drawn = redrawn_edges(moved[use], pred[use])
        low, high = np.quantile(drawn, [0.05, 0.95])
        print(f"  {name:9s} {edge(moved[use], pred[use]):+6.2f}%   90% between {low:+.2f}% and {high:+.2f}%"
              f"   better in {np.mean(drawn > 0):.0%} of {REDRAWS:,} redrawn histories")
    print(pd.DataFrame({n: {y: edge(moved[year == y], p[year == y]) for y in years} for n, p in preds.items()}).round(1).to_string())

    level, days = cfg["ensemble"]["range_level"], cfg["ensemble"]["calibration_days"]
    print(f"\n3. Price range, aim {level:.0%}. The score counts width and misses, lower is better")
    ranges = compare_widths(moved, ensemble, np.exp(log_vol), level, days)
    if ranges.empty:
        print("  not enough days, use an earlier --first-year")
    else:
        r = ranges.mean()
        for name, kind in (("in use", ""), ("fixed width", "fixed_")):
            print(f"  {name:12s} held {r[kind + 'held']:.1%}   average width +/-{r[kind + 'width']:.2%}   score {100 * r[kind + 'score']:.2f}")

    limit, over = suggest_move_limit(close[close.index >= MOVES_SINCE].pct_change().dropna())
    print("\n4. Suggested limits")
    print(f"  days since {MOVES_SINCE[:4]} with a bigger move: " + "  ".join(f"{k:.0%}: {n}" for k, n in over.items()))
    print(verdict("max_daily_move", limit, commodity.max_daily_move))
    # as in monitoring/check_error.py: the miss as a share of the real price
    window = cfg["monitoring"]["rolling_window_days"]
    limit, shares = suggest_error_limit(np.abs(moved - lgbm)[use] / (1 + moved[use]), window)
    print(f"  share of days with LightGBM's {window}-day error above: " + "  ".join(f"{k:.0%}: {n:.0%}" for k, n in shares.items()))
    print(verdict("retrain_threshold", limit, commodity.retrain_threshold))


if __name__ == "__main__":
    main()
