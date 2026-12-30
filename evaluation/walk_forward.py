"""Shared by monte_carlo.py and sensitivity.py: yearly forecasts and how good they are."""
import os

import duckdb
import lightgbm as lgb
import numpy as np
import pandas as pd

from commodities import arguments
from common import DB_PATH, FEATURES, TARGET, VOL_FEATURES, VOL_TARGET
from training.splits import train_before

FIRST_YEAR = 2012      # earlier years are only used for training
RECENT_YEAR = 2024     # results are also shown from this year on

# same settings as training/train_lgbm.py and training/challenger.py
LGBM_SETTINGS = {"n_estimators": 200, "learning_rate": 0.03, "num_leaves": 15, "verbose": -1}


def make_lgbm(**changes):
    # one thread each, because many models are trained at the same time
    return lgb.LGBMRegressor(**{**LGBM_SETTINGS, "n_jobs": 1, **changes})


def options(description):
    """Command line options that both tests have."""
    parser = arguments(description)
    parser.add_argument("--first-year", type=int, default=FIRST_YEAR)
    parser.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 2) - 1),
                        help="models trained at the same time")
    return parser


def load_features(commodity):
    con = duckdb.connect(DB_PATH, read_only=True)
    df = con.execute(f"SELECT * FROM {commodity.features_table} ORDER BY date").df()
    con.close()
    missing = [c for c in [*VOL_FEATURES, VOL_TARGET] if c not in df]
    if missing:
        raise SystemExit(f"{commodity.features_table} has no {missing[0]}. Run features/build_features.py first.")
    return df


def walk_forward(df, make_model, years, features=FEATURES, target=TARGET, history_days=None):
    """Forecasts for each year, made by a model trained only on answers known before it."""
    pred = pd.Series(np.nan, index=df.index)
    for year in years:
        rows = df.index[df["date"].dt.year == year]
        train = train_before(df, f"{year}-01-01").dropna(subset=[*features, target])
        if history_days:
            train = train.iloc[-history_days:]
        pred[rows] = make_model().fit(train[features], train[target]).predict(df.loc[rows, features])
    return pred.to_numpy()


def edge(moved, pred):
    """How much smaller the average error is than naive, in %. Above 0 beats naive."""
    known = ~(np.isnan(moved) | np.isnan(pred))
    moved, pred = moved[known], pred[known]
    return 100 * (1 - np.abs(moved - pred).mean() / np.abs(moved).mean())


def edges(df, pred):
    """The edge over all forecast years, and over the recent years only."""
    moved, recent = df[TARGET].to_numpy(), (df["date"].dt.year >= RECENT_YEAR).to_numpy()
    return edge(moved, pred), edge(moved[recent], pred[recent])
