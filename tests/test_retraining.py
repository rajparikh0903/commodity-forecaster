from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import pytest
import yaml
from sklearn.linear_model import LinearRegression

from commodities import load
from common import DRIFT_FEATURES, FEATURES, HORIZON, TARGET
from evaluation.retraining import (ALARMS, RULES, SETUPS, History, drift_shares, error_alarm,
                                   verdict)

CFG = yaml.safe_load((Path(__file__).resolve().parents[1] / "configs" / "settings.yaml").read_text())
DAY = 720          # a day in October 2024, in the made-up history


def made_up_features():
    rng = np.random.default_rng(0)
    days = pd.bdate_range("2022-01-03", "2025-12-31")
    df = pd.DataFrame(rng.normal(0, 0.01, (len(days), len(FEATURES))), columns=FEATURES)
    df["close"] = 2000 * np.exp(rng.normal(0, 0.01, len(days)).cumsum())
    df[TARGET] = df["close"].shift(-HORIZON) / df["close"] - 1
    df.insert(0, "date", days)
    df.loc[df["date"].between("2024-06-01", "2024-08-15"), DRIFT_FEATURES] += 0.02   # a drift
    return df


def history(df):
    return History(df, 2024, CFG, load("gold").retrain_threshold, LinearRegression)


@pytest.fixture(scope="module")
def past():
    return history(made_up_features())


@pytest.fixture(scope="module")
def changed():
    """The same history until DAY, and very different afterwards."""
    df = made_up_features()
    df.loc[DAY + 1:, FEATURES] = 5.0
    df.loc[DAY + 1:, "close"] = 9000.0
    df.loc[DAY + 1 - HORIZON:, TARGET] = 3.0          # not known yet at the end of DAY
    return history(df)


@pytest.mark.parametrize("setup", SETUPS.values(), ids=list(SETUPS))
def test_no_rule_sees_the_future(past, changed, setup):
    for rule in RULES:
        before, days, _ = past.replay(rule, **setup)
        after, later_days, _ = changed.replay(rule, **setup)
        # equal except for rounding in the last digits
        np.testing.assert_allclose(before[:DAY + 1], after[:DAY + 1], rtol=1e-9)
        assert not np.allclose(before[DAY + 1:], after[DAY + 1:])
        # the decision at the end of the day is the same too
        assert [d for d in days if d <= DAY] == [d for d in later_days if d <= DAY]


def test_each_rule_retrains_on_the_right_days(past):
    df = made_up_features()
    simple = SETUPS["1. Simple"]

    never, days, _ = past.replay("never", **simple)
    assert days == []
    _, days, taken = past.replay("monthly", **simple)
    assert len(days) == taken == 23                    # two years, without the first month
    assert df["date"][days].dt.to_period("M").is_unique
    assert df["date"][days].dt.day.max() <= 4          # first weekday of the month

    drift, days, _ = past.replay("drift", **simple)
    assert past.drift[days].all()
    assert np.diff(days).min() >= 20
    assert df["date"][days[0]] > pd.Timestamp("2024-06-01")
    # the new model is used from the next day on, and not on the day itself
    np.testing.assert_array_equal(drift[:days[0] + 1], never[:days[0] + 1])
    assert drift[days[0] + 1] != never[days[0] + 1]

    _, days, _ = past.replay("drift", **SETUPS["3. No wait"])
    assert days == [d for d in range(past.first, len(df)) if past.drift[d]]


def test_new_model_must_win_the_contest():
    past = history(made_up_features())
    day = past.first + 100
    old, new = past.train_end(past.first - 1, True), past.train_end(day, True)
    test = slice(day + 1 - HORIZON - past.test_days, day + 1 - HORIZON)
    moved = past.moved[test]

    def takes_over(new_miss, old_miss):
        past.forecasts[new][test] = moved * new_miss
        past.forecasts[old][test] = moved * old_miss
        return past.replay(frozenset([day]), contest=True, wait=1)[2] == 1

    assert takes_over(0.9, 0.5)             # best of the three
    assert not takes_over(0.5, 0.9)         # worse than the old model
    assert not takes_over(-0.1, -0.5)       # better than the old one, worse than naive


def test_wait_is_the_live_one():
    assert SETUPS["2. As live"] == {"contest": True, "wait": CFG["monitoring"]["retrain_wait_days"]}


def test_drift_check_is_the_live_one(project):
    project.run("ingestion/build_dataset.py")
    project.run("features/build_features.py")
    project.run("predictions/create_log.py")
    project.run("monitoring/check_drift.py")

    with duckdb.connect(project.db, read_only=True) as con:
        df = con.execute("SELECT * FROM gold_features ORDER BY date").df()
        live = con.execute("SELECT drift_share FROM drift_log").fetchone()[0]
    assert live > 0
    assert drift_shares(df, [len(df) - 1])[-1] == pytest.approx(live)


@pytest.mark.parametrize("size, miss, alarm", [
    (0.01, 0.5, False), (0.01, 1.5, True), (0.05, 0.9, True)])   # fine, worse than naive, too high
def test_error_alarm_is_the_live_one(project, size, miss, alarm):
    moved = size * np.where(np.arange(30) % 2, 1, -1)
    pred = moved * (1 - miss)
    pred[:10] = 9.0                                    # too old to count
    project.run("predictions/create_log.py")
    with duckdb.connect(project.db) as con:
        for i, (m, p) in enumerate(zip(moved, pred)):
            for model, forecast in [("lgbm", p), ("naive", 0)]:
                con.execute("INSERT INTO prediction_log (commodity, made_on, model, horizon, base_price, pred_price, actual_price, abs_error) "
                            "VALUES ('gold', DATE '2025-01-01' + ?, ?, 5, 1000, ?, ?, ?)",
                            [i, model, 1000 * (1 + forecast), 1000 * (1 + m), 1000 * abs(m - forecast)])

    project.run("monitoring/check_error.py")

    with duckdb.connect(project.db, read_only=True) as con:
        assert con.execute("SELECT error_alarm FROM monitor_log").fetchone() == (alarm,)
    assert error_alarm(moved, pred, CFG["monitoring"]["rolling_window_days"],
                       load("gold").retrain_threshold) == alarm


def test_verdict_needs_proof_before_it_picks_an_alarm():
    table = pd.DataFrame({"since": [0.0, 0.1, 1.0, 0.0, 0.0], "retrains": [0, 23, 9, 50, 55],
                          "beats never": [np.nan, 0.6, 0.99, 0.5, 0.5],
                          "beats monthly": [0.4, np.nan, 0.99, 0.5, 0.5],
                          "luck": [np.nan, np.nan, 0.01, 0.5, 0.5]}, index=RULES)
    close = {rule: np.random.default_rng(i).normal(0, 1, 1000) for i, rule in enumerate(RULES)}
    assert verdict(table, close)[0] == "drift"

    table.loc["drift", "luck"] = 0.3                   # other dates do as well
    assert verdict(table, close)[0] == "never"

    close["never"] = close["never"] - 10               # clearly worse than the best
    assert verdict(table, close)[0] == "drift"         # fewest retrains of the rest
    assert set(ALARMS) < set(RULES)


def test_script_runs_and_leaves_the_database_alone(project):
    project.run("ingestion/build_dataset.py")
    project.run("features/build_features.py")
    before = Path(project.db).read_bytes()

    out = project.run("evaluation/retraining.py", "--first-year", "2025", "--jobs", "2",
                      "--slides", "5").stdout

    for name in SETUPS:
        assert name in out
    assert out.count("->") == 3
    assert Path(project.db).read_bytes() == before
