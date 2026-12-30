"""Sensitivity test: how much do the results change when something small changes?

    python evaluation/sensitivity.py --commodity gold                 # a few minutes

A. Settings: retrain with other settings, random seeds and lengths of history.
B. Clues: shuffle or nudge one clue at a time.
C. Late data: use only the FRED values that were already published on each day.
D. Range: set its width from fewer or more past days.

The settings are compared on the same years they are scored on, so the best one here
is not proven to be the best one for the future.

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

from common import FEATURES, HORIZON, TARGET, VOL_FEATURES, VOL_TARGET
from evaluation import results
from evaluation.walk_forward import FIRST_YEAR, edges, load_features, make_lgbm, options, walk_forward
from training.ensemble import make_price_model, make_volatility_model, range_width
from training.splits import train_before

SETTINGS = {
    "lgbm": [{}, {"n_estimators": 50}, {"n_estimators": 100}, {"n_estimators": 400},
             {"learning_rate": 0.01}, {"learning_rate": 0.1},
             {"num_leaves": 4}, {"num_leaves": 7}, {"num_leaves": 31},
             {"min_child_samples": 100}, {"min_child_samples": 300},
             {"n_estimators": 50, "num_leaves": 7, "min_child_samples": 300}],
    "ensemble": [{}, {"extra_trees__random_state": 1}, {"extra_trees__random_state": 2},
                 {"extra_trees__min_samples_leaf": 20}, {"extra_trees__min_samples_leaf": 100},
                 {"neighbours__kneighborsregressor__n_neighbors": 75},
                 {"neighbours__kneighborsregressor__n_neighbors": 300},
                 {"weights": [1, 1, 0, 0]}],
}
HISTORY_YEARS = (5, 10)
RANGE_DAYS = (60, 120, 250, 500)
SHUFFLES = 3


def make(name, changes=None):
    model = make_lgbm() if name == "lgbm" else make_price_model()
    return model.set_params(**(changes or {}))


def score(df, name, years, changes, history_days=None):
    return edges(df, walk_forward(df, lambda: make(name, changes), years,
                                  history_days=history_days))


def late_clues(df):
    """The clues as they looked on the day, when FRED had not published everything yet.

    Yields arrive one trading day late. The dollar index arrives on Mondays, up to the
    Friday before. The gaps are filled with the last known value, as in build_dataset.py.
    """
    late = df.copy()
    real_yield, dollar = df["real_yield_10y"], df["dollar_index"].to_numpy()
    late["yield_chg"] = late["real_yield_chg"] = 0.0     # today's value repeats yesterday's
    late["real_yield"] = real_yield.shift(1)
    late["ry_5d"] = real_yield.shift(1) - real_yield.shift(5)

    row = np.arange(len(df))
    friday = df["date"] - pd.to_timedelta(df["date"].dt.weekday + 3, unit="D")
    newest = np.searchsorted(df["date"].to_numpy(), friday.to_numpy(), side="right") - 1
    for name, days in [("dollar_chg", 1), ("dollar_5d", 5)]:
        before = np.minimum(row - days, newest)
        change = dollar[newest] / dollar[before] - 1
        late[name] = np.where((newest >= 0) & (before >= 0), change, np.nan)
    return late


def one_year(df, late, name, year):
    """One year's forecasts: normal, with each clue shuffled or nudged, and with late data."""
    rows = df.index[df["date"].dt.year == year]
    train = train_before(df, f"{year}-01-01")
    model = make(name).fit(train[FEATURES], train[TARGET])
    clues, rng = df.loc[rows, FEATURES], np.random.default_rng(year)

    done = {"rows": rows, "normal": model.predict(clues), "shuffled": {}, "nudged": {}}
    for clue in FEATURES:
        done["shuffled"][clue] = [
            model.predict(clues.assign(**{clue: rng.permutation(clues[clue])}))
            for _ in range(SHUFFLES)]
        step = train[clue].iloc[-250:].std()             # a typical change in the last year
        done["nudged"][clue] = np.mean([
            np.abs(model.predict(clues.assign(**{clue: clues[clue] + s})) - done["normal"])
            for s in (step, -step)])

    late_train = train_before(late, f"{year}-01-01").dropna(subset=FEATURES)
    done["late"] = model.predict(late.loc[rows, FEATURES])
    done["late_trained"] = (make(name).fit(late_train[FEATURES], late_train[TARGET])
                            .predict(late.loc[rows, FEATURES]))
    return done


def join_years(df, done, pick):
    """One column of forecasts out of the separate years."""
    pred = np.full(len(df), np.nan)
    for year in done:
        pred[year["rows"]] = pick(year)
    return pred


def show(label, result):
    print(f"  {label:66s}{result[0]:+7.2f} |{result[1]:+7.2f}")


def main():
    args = options("Sensitivity test").parse_args()
    with open("configs/settings.yaml") as f:
        cfg = yaml.safe_load(f)["ensemble"]

    df = load_features(args.commodity)
    late = late_clues(df)
    years = range(args.first_year, df["date"].dt.year.max() + 1)
    trials = [(name, changes, None) for name in SETTINGS for changes in SETTINGS[name]]
    trials += [(name, {}, n * 252) for name in SETTINGS for n in HISTORY_YEARS]

    # everything that trains a model goes through one pool, the slowest first
    with Parallel(n_jobs=args.jobs) as pool:
        by_year = pool(delayed(one_year)(df, late, name, year)
                       for name in ("ensemble", "lgbm") for year in years)
        log_vol, *scores = pool(
            [delayed(walk_forward)(df, make_volatility_model, years, VOL_FEATURES, VOL_TARGET)]
            + [delayed(score)(df, name, years, changes, days) for name, changes, days in trials])
    done = {"ensemble": by_year[:len(years)], "lgbm": by_year[len(years):]}

    print("Edge over naive in %: all years | recent years")
    print("\nA. Settings")
    for (name, changes, days), result in zip(trials, scores):
        what = ", ".join(f"{k.split('__')[-1]}={v}" for k, v in changes.items()) or "as used"
        show(f"{name:9s} " + (f"trained on the last {days // 252} years" if days else what), result)

    if args.first_year == FIRST_YEAR:       # the edge over all years, for every setting tried
        tried = {m: [r[0] for (name, _, days), r in zip(trials, scores) if name == m and not days] for m in SETTINGS}
        results.save(args.commodity, "settings", df, {m: {"lowest_edge_percent": round(min(e), 1), "highest_edge_percent": round(max(e), 1)}
                                      for m, e in tried.items()})

    price = df["close"].iloc[-1]
    for name in SETTINGS:
        normal = edges(df, join_years(df, done[name], lambda y: y["normal"]))
        print(f"\nB. {name}: edge lost when a clue is shuffled, and how far a typical change"
              f"\n   in it moves the forecast (at ${price:,.0f}, model of {years[-1]})")
        nudged = done[name][-1]["nudged"]
        for clue in sorted(FEATURES, key=lambda c: -nudged[c]):
            shuffled = np.mean([edges(df, join_years(df, done[name], lambda y: y["shuffled"][clue][i]))
                                for i in range(SHUFFLES)], axis=0)
            lost = np.subtract(normal, shuffled)
            print(f"  {clue:16s}{lost[0]:+7.2f} |{lost[1]:+7.2f}    ${nudged[clue] * price:.1f}")

        print(f"\nC. {name}: late data")
        show("final values (what the backtest sees)", normal)
        show("late values in the forecast (what happens live)",
             edges(df, join_years(df, done[name], lambda y: y["late"])))
        show("late values in training and forecast",
             edges(df, join_years(df, done[name], lambda y: y["late_trained"])))

    level = cfg["range_level"]
    print(f"\nD. Range that aims for {level:.0%}, set from the last N days")
    moved, vol = df[TARGET].to_numpy(), np.exp(log_vol)
    miss = np.abs(moved - join_years(df, done["ensemble"], lambda y: y["normal"]))
    first = np.flatnonzero(~np.isnan(vol))[0] + max(RANGE_DAYS) + HORIZON
    scored = [t for t in range(first, len(df)) if not np.isnan(moved[t])]
    if not scored:
        print("  not enough days, use an earlier --first-year")
        return
    for days in RANGE_DAYS:
        width = np.array([range_width((miss / vol)[t - HORIZON - days + 1:t - HORIZON + 1],
                                      vol[t], level) for t in scored])
        print(f"  {days:4d} days: held {np.mean(miss[scored] <= width):.1%}, +/-{width.mean():.2%}")


if __name__ == "__main__":
    main()
