"""Retraining experiment: when should the model be replaced?

    python evaluation/retraining.py --commodity gold                  # a few minutes

Replays the past day by day. Each day LightGBM makes a forecast, then a rule decides
whether to retrain. A new model is used from the next day on. The rules are compared
in three setups:

1. Simple: the new model takes over at once. Alarms wait 20 trading days between retrains.
2. As live: the new model must also beat the old one and naive first, as in
   training/challenger.py. The live system uses this setup with "drift or error".
3. No wait: the same contest, but alarms can retrain every day.

How a rule wins was fixed before the first run, see verdict().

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
from scipy.stats import ks_2samp

from common import DRIFT_FEATURES, FEATURES, HORIZON, TARGET
from evaluation import results
from evaluation.monte_carlo import chance_of_luck, redrawn_edges
from evaluation.walk_forward import FIRST_YEAR, RECENT_YEAR, edge, load_features, make_lgbm, options

RULES = ["never", "monthly", "drift", "error", "drift or error"]
ALARMS = RULES[2:]
SETUPS = {"1. Simple": {"contest": False, "wait": 20},
          "2. As live": {"contest": True, "wait": 20},
          "3. No wait": {"contest": True, "wait": 1}}
SURE = 0.95       # share of redrawn histories a rule must win to count as better


def drift_shares(df, days=None):
    """Share of drifted inputs at the end of each day, as in monitoring/check_drift.py.

    Evidently uses this same test when it compares so few rows.
    """
    clues, shares = df[DRIFT_FEATURES].to_numpy(), np.zeros(len(df))
    for i in range(279, len(df)) if days is None else days:
        recent, before = clues[i - 29:i + 1], clues[i - 279:i - 29]
        shares[i] = np.mean([ks_2samp(before[:, c], recent[:, c]).pvalue < 0.05
                             for c in range(clues.shape[1])])
    return shares


def error_alarm(moved, pred, window, limit):
    """As in monitoring/check_error.py: the error is too high, or worse than naive.

    moved, pred: the real and forecast moves of the scored forecasts, oldest first.
    """
    moved, pred = moved[-window:], pred[-window:]
    if len(moved) == 0:
        return False
    model, naive = np.mean(np.abs(moved - pred) / (1 + moved)), np.mean(np.abs(moved) / (1 + moved))
    return bool(model > limit or model > naive)


def fit_and_forecast(df, make_model, end):
    """Forecasts for every later row, by a model trained on the rows before `end`."""
    pred = np.full(len(df), np.nan)
    train = df.iloc[:end]
    pred[end:] = make_model().fit(train[FEATURES], train[TARGET]).predict(df[FEATURES].iloc[end:])
    return pred


class History:
    """The past, and what a model trained on any day would have forecast."""

    def __init__(self, df, first_year, cfg, limit, make_model=make_lgbm, pool=None):
        pool = pool or Parallel(n_jobs=1)
        self.first = int(np.argmax(df["date"].dt.year >= first_year))   # first replayed day
        self.size = len(df)
        self.moved, self.price = df[TARGET].to_numpy(), df["close"].to_numpy()
        self.window = cfg["monitoring"]["rolling_window_days"]
        self.limit = limit              # alarm above this error, from the commodity's config
        self.test_days = cfg["registry"]["compare_window_days"]

        month = df["date"].dt.to_period("M")
        self.new_month = (month != month.shift()).to_numpy()
        days = np.arange(max(279, self.first), self.size)
        parts = pool(delayed(drift_shares)(df, part) for part in np.array_split(days, 24))
        self.drift = sum(parts) >= cfg["monitoring"]["drift_share_threshold"]

        # the same model can be needed by many rules, so each one is trained only once
        ends = range(self.train_end(self.first - 1, True), self.train_end(self.size - 1, False) + 1)
        self.forecasts = dict(zip(ends, pool(
            delayed(fit_and_forecast)(df, make_model, end) for end in ends)))

    def train_end(self, day, contest):
        """Number of rows used by a model trained at the end of this day.

        The last HORIZON answers are not known yet. For the contest, the test days are
        left out too, with a gap so that no training answer reaches them.
        """
        known = day + 1 - HORIZON
        return known - (self.test_days + HORIZON) if contest else known

    def contest_errors(self, day, end):
        """Average error in dollars over the contest days: this model's, and naive's."""
        known = day + 1 - HORIZON
        test = slice(known - self.test_days, known)
        moved, price = self.moved[test], self.price[test]
        return (np.mean(price * np.abs(moved - self.forecasts[end][test])),
                np.mean(price * np.abs(moved)))

    def is_due(self, rule, day, pred):
        """Does this rule ask for a new model at the end of this day?"""
        if rule == "monthly":
            return self.new_month[day] and day > self.first
        scored = slice(self.first, max(self.first, day + 1 - HORIZON))
        return ("drift" in rule and self.drift[day]
                or "error" in rule and error_alarm(self.moved[scored], pred[scored],
                                                   self.window, self.limit))

    def replay(self, rule, contest, wait):
        """One rule's forecasts, the days it retrained and how many new models took over.

        rule: a name from RULES, or a frozenset of days to retrain on.
        """
        fixed_days = isinstance(rule, frozenset)
        wait = wait if rule in ALARMS else 1
        model, last = self.train_end(self.first - 1, contest), self.first - 1
        pred, retrained, taken = np.full(self.size, np.nan), [], 0
        pred[self.first:] = self.forecasts[model][self.first:]
        for day in sorted(rule) if fixed_days else range(self.first, self.size):
            if not fixed_days and (day - last < wait or not self.is_due(rule, day, pred)):
                continue
            last, new = day, self.train_end(day, contest)
            retrained.append(day)
            if contest:
                error, naive = self.contest_errors(day, new)
                if not (error < self.contest_errors(day, model)[0] and error < naive):
                    continue
            model, taken = new, taken + 1
            pred[day + 1:] = self.forecasts[new][day + 1:]     # used from the next day on
        return pred, retrained, taken

    def slid_edges(self, retrained, contest, slides, seed=0):
        """The edge when the same retrains happen at other times, so their timing cannot help."""
        span, rng, result = self.size - self.first, np.random.default_rng(seed), []
        for _ in range(slides):
            slide = rng.integers(span // 10, span - span // 10)
            days = frozenset(self.first + (day - self.first + slide) % span for day in retrained)
            result.append(edge(self.moved, self.replay(days, contest, 1)[0]))
        return result


def compare(history, year, setup, periods, slides):
    """One row per rule, and each rule's edge in the redrawn histories."""
    rows, drawn = {}, {}
    for rule in RULES:
        pred, retrained, taken = history.replay(rule, **setup)
        rows[rule] = {f"since {p}": edge(history.moved[year >= p], pred[year >= p]) for p in periods}
        rows[rule] |= {"retrains": len(retrained), "took over": taken}
        drawn[rule] = redrawn_edges(history.moved, pred)       # same redraws for every rule
        for other in ("never", "monthly"):
            rows[rule][f"beats {other}"] = (np.mean(drawn[rule] > drawn[other])
                                            if rule in ALARMS else np.nan)
        if rule in ALARMS:
            slid = history.slid_edges(retrained, setup["contest"], slides)
            rows[rule]["luck"] = chance_of_luck(edge(history.moved, pred), slid)
    rows["monthly"]["beats never"] = np.mean(drawn["monthly"] > drawn["never"])
    return pd.DataFrame(rows).T, drawn


def verdict(table, drawn):
    """The rule to use. An alarm must beat never and monthly, and not by luck.

    If none does, use the rule with the fewest retrains among those that are about as
    good as the best one.
    """
    score = table.iloc[:, 0].astype(float)
    winners = [rule for rule in ALARMS
               if min(table.loc[rule, ["beats never", "beats monthly"]]) >= SURE
               and table.loc[rule, "luck"] <= 1 - SURE]
    if winners:
        return max(winners, key=score.get), "its alarm beats never and monthly, and not by luck"
    best = score.idxmax()
    equal = [rule for rule in RULES if np.mean(drawn[best] > drawn[rule]) < SURE]
    pick = min(equal, key=lambda rule: table.loc[rule, "retrains"])
    return pick, "no alarm is proven better; fewest retrains among: " + ", ".join(equal)


def show(table):
    percent = lambda x: "" if pd.isna(x) else f"{x:.0%}"
    count = lambda x: f"{x:.0f}"
    formats = {c: "{:+.2f}%".format if c.startswith("since") else
               count if c in ("retrains", "took over") else percent for c in table}
    print(table.astype(float).to_string(formatters=formats))


def main():
    parser = options("Retraining experiment")
    parser.add_argument("--slides", type=int, default=200, help="moved alarm dates in the luck check")
    args = parser.parse_args()
    with open("configs/settings.yaml") as f:
        cfg = yaml.safe_load(f)

    df = load_features(args.commodity)
    year = df["date"].dt.year.to_numpy()
    periods = list(dict.fromkeys([args.first_year, max(args.first_year, RECENT_YEAR)]))
    with Parallel(n_jobs=args.jobs) as pool:
        history = History(df, args.first_year, cfg, args.commodity.retrain_threshold, pool=pool)

    print(f"Edge over naive, {history.size - history.first} days up to {df['date'].iloc[-1].date()}")
    print("beats: share of 10,000 redrawn histories where the rule is better")
    print("luck: chance that retraining at other times does at least as well")
    rules = []      # for results.json
    for name, setup in SETUPS.items():
        table, drawn = compare(history, year, setup, periods, args.slides)
        print(f"\n{name}")
        show(table)
        rule, why = verdict(table, drawn)
        print(f"  -> {rule} ({why})", flush=True)
        if setup["contest"]:
            kept = RULES if setup["wait"] > 1 else ["drift or error"]      # without a wait: the rule used before
            rules += [{"rule": r, "wait_days": setup["wait"] if r in ALARMS else None,
                       "edge_percent": round(float(table.loc[r].iloc[0]), 1),
                       "retrains": int(table.loc[r, "retrains"])} for r in kept]

    if args.first_year == FIRST_YEAR:
        results.save(args.commodity, "retraining", df, {"first_year": args.first_year, "days": int(history.size - history.first),
                                        "in_use": {"rule": "drift or error", "wait_days": SETUPS["2. As live"]["wait"]},
                                        "rules": rules})


if __name__ == "__main__":
    main()
