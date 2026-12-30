"""Monte Carlo test: is the edge over naive real, or luck?

    python evaluation/monte_carlo.py --commodity gold                 # a few minutes
    python evaluation/monte_carlo.py --commodity gold --worlds 200    # slower, more exact

1. Redrawn histories: how often would each model beat naive if the past had gone differently?
2. Luck test: how good do the models look when their clues carry no information?
3. Price paths: does a simulated price range hold better than the one in use?

It only reads the database. It is not part of the daily run. With the standard settings
the results go into evaluation/results.json.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # project folder

import numpy as np
import pandas as pd
import yaml
from joblib import Parallel, delayed
from sklearn.dummy import DummyRegressor

from common import FEATURES, HORIZON, TARGET, VOL_FEATURES, VOL_TARGET
from evaluation import results
from evaluation.walk_forward import (FIRST_YEAR, RECENT_YEAR, edge, edges, load_features, make_lgbm,
                                     options, walk_forward)
from training.ensemble import make_price_model, make_volatility_model, range_width

MODELS = {"lgbm": make_lgbm, "ensemble": make_price_model,
          "average move": DummyRegressor}       # only knows that the price drifts up
REDRAWS = 10_000
BLOCK = 20        # days redrawn together, because days close together share surprises
PATHS = 10_000


def redrawn_edges(moved, pred, seed=0):
    """The edge over naive in REDRAWS histories, each made of random blocks of the real one."""
    known = ~(np.isnan(moved) | np.isnan(pred))
    model_error, naive_error = np.abs(moved - pred)[known], np.abs(moved)[known]
    days = len(naive_error)
    starts = np.random.default_rng(seed).integers(0, days, (REDRAWS, -(-days // BLOCK)))

    def total(error):
        running = np.concatenate([[0], np.cumsum(np.concatenate([error, error[:BLOCK]]))])
        return (running[starts + BLOCK] - running[starts]).sum(axis=1)

    return 100 * (1 - total(model_error) / total(naive_error))


def lucky_world(df, make_model, years, seed):
    """The edges when the clues belong to other days, so they cannot help.

    The prices stay in place, so the real upward drift is the same in every world.
    """
    world = df.copy()
    slide = np.random.default_rng(seed).integers(len(df) // 10, len(df) - len(df) // 10)
    world[FEATURES] = np.roll(world[FEATURES].to_numpy(), slide, axis=0)
    return edges(world, walk_forward(world, make_model, years))


def chance_of_luck(real, worlds):
    """Share of worlds at least as good as the real result, counting the real one."""
    return (1 + np.sum(np.asarray(worlds) >= real)) / (1 + len(worlds))


def compare_ranges(moved, pred, vol, daily_move, level, days):
    """For each day: did the simulated range and the current range hold, and how wide were they?"""
    rng = np.random.default_rng(0)
    surprise = np.append(np.nan, daily_move[1:] / vol[:-1])    # move / volatility predicted the day before
    error = np.abs(moved - pred) / vol
    first = np.flatnonzero(~np.isnan(vol))[0] + days + HORIZON
    rows = []
    for t in range(first, len(moved)):
        if np.isnan(moved[t]):
            continue
        steps = rng.choice(surprise[t - days + 1:t + 1], (PATHS, HORIZON))
        path_end = np.exp(steps.sum(axis=1) * vol[t]) - 1
        low, high = np.quantile(path_end - np.median(path_end), [(1 - level) / 2, (1 + level) / 2])
        # the newest HORIZON errors are left out: their answers are not known on day t
        width = range_width(error[t - HORIZON - days + 1:t - HORIZON + 1], vol[t], level)
        miss = moved[t] - pred[t]
        rows.append((low <= miss <= high, (high - low) / 2, abs(miss) <= width, width))
    return pd.DataFrame(rows, columns=["paths_held", "paths_width", "current_held", "current_width"],
                        dtype=float)


def main():
    parser = options("Monte Carlo test")
    parser.add_argument("--worlds", type=int, default=60, help="fake worlds in the luck test")
    args = parser.parse_args()
    with open("configs/settings.yaml") as f:
        cfg = yaml.safe_load(f)["ensemble"]

    df = load_features(args.commodity)
    year, moved = df["date"].dt.year.to_numpy(), df[TARGET].to_numpy()
    years = range(args.first_year, year.max() + 1)
    periods = list(dict.fromkeys([args.first_year, max(args.first_year, RECENT_YEAR)]))

    with Parallel(n_jobs=args.jobs) as pool:
        *preds, log_vol = pool(
            [delayed(walk_forward)(df, make, years) for make in MODELS.values()]
            + [delayed(walk_forward)(df, make_volatility_model, years, VOL_FEATURES, VOL_TARGET)])
        preds = dict(zip(MODELS, preds))

        accuracy = []       # for results.json
        print(f"1. Edge over naive in {REDRAWS:,} redrawn histories")
        for first in periods:
            use = year >= first
            for name, pred in preds.items():
                drawn = redrawn_edges(moved[use], pred[use])
                low, high = np.quantile(drawn, [0.05, 0.95])
                if name != "average move":
                    accuracy.append({"model": name, "first_year": first, "last_year": int(year.max()),
                                     "edge_percent": round(edge(moved[use], pred[use]), 1),
                                     "beats_naive_percent": round(100 * np.mean(drawn > 0))})
                print(f"  {first}-{year.max()}  {name:13s} {edge(moved[use], pred[use]):+6.2f}%"
                      f"   90% between {low:+.2f}% and {high:+.2f}%"
                      f"   beats naive in {np.mean(drawn > 0):.0%}")
        print("  each year:")
        table = {name: {y: edge(moved[year == y], pred[year == y]) for y in years}
                 for name, pred in preds.items()}
        print(pd.DataFrame(table).round(1).to_string(), flush=True)

        print(f"\n2. Luck test, {args.worlds} worlds where the clues carry no information")
        names = ["lgbm", "ensemble"]
        worlds = pool(delayed(lucky_world)(df, MODELS[name], years, seed)
                      for name in names for seed in range(args.worlds))
        for i, name in enumerate(names):
            lucky = np.array(worlds[i * args.worlds:(i + 1) * args.worlds])
            for j, first in enumerate(periods):
                real = edges(df, preds[name])[j]
                row = next(r for r in accuracy if r["model"] == name and r["first_year"] == first)
                row["luck_percent"] = round(100 * chance_of_luck(real, lucky[:, j]))
                print(f"  {first}-{year.max()}  {name:9s} real {real:+6.2f}%"
                      f"   typical luck {np.median(lucky[:, j]):+6.2f}%"
                      f"   chance of luck {chance_of_luck(real, lucky[:, j]):.0%}")

    print(f"\n3. Price range from {PATHS:,} simulated paths a day, against the range in use")
    daily_move = np.log(df["close"]).diff().to_numpy()
    for level in (0.5, cfg["range_level"], 0.95):
        days = compare_ranges(moved, preds["ensemble"], np.exp(log_vol), daily_move,
                              level, cfg["calibration_days"])
        if days.empty:
            print("  not enough days, use an earlier --first-year")
            break
        r = days.mean()
        print(f"  aim {level:.0%}:  paths held {r['paths_held']:.1%} (+/-{r['paths_width']:.2%})"
              f"   in use held {r['current_held']:.1%} (+/-{r['current_width']:.2%})")
        if level == cfg["range_level"]:
            price_range = {"aim_percent": round(100 * level), "held_percent": round(100 * r["current_held"], 1),
                           "simulated_held_percent": round(100 * r["paths_held"], 1)}

    if args.first_year == FIRST_YEAR and args.worlds == parser.get_default("worlds"):
        lost = sum(e < 0 for e in table["lgbm"].values())
        results.save(args.commodity, "accuracy", df, {"results": accuracy, "lgbm_years_lost": int(lost), "years": len(years)})
        results.save(args.commodity, "price_range", df, price_range)


if __name__ == "__main__":
    main()
