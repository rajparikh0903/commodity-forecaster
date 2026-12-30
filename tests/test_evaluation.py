import ast
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from common import FEATURES, HORIZON, TARGET
from evaluation.monte_carlo import chance_of_luck, compare_ranges, lucky_world, redrawn_edges
from evaluation.sensitivity import late_clues
from evaluation.walk_forward import LGBM_SETTINGS, edge, edges, make_lgbm, walk_forward

ROOT = Path(__file__).resolve().parents[1]


def made_up_features():
    rng = np.random.default_rng(0)
    days = pd.bdate_range("2021-01-01", "2025-12-31")
    df = pd.DataFrame(rng.normal(0, 0.01, (len(days), len(FEATURES) + 1)),
                      columns=[*FEATURES, TARGET])
    df.insert(0, "date", days)
    return df


def test_edge_compares_the_error_with_naive():
    moved = np.array([0.01, -0.02, 0.03, np.nan])
    assert edge(moved, moved) == pytest.approx(100)            # perfect forecast
    assert edge(moved, moved * 0) == pytest.approx(0)          # the naive forecast itself
    assert edge(moved, -moved) == pytest.approx(-100)          # twice the naive error


def test_yearly_forecasts_never_see_answers_from_their_own_year():
    df = made_up_features()
    start = df.index[df["date"] >= "2025-01-01"][0]
    before = walk_forward(df, make_lgbm, [2025])

    future = df.copy()
    future.loc[start - HORIZON:, TARGET] = 9.0        # not known yet on 1 January
    np.testing.assert_array_equal(before, walk_forward(future, make_lgbm, [2025]))

    known = df.copy()
    known.loc[:start - HORIZON - 1, TARGET] += 9.0
    assert (walk_forward(known, make_lgbm, [2025])[start:] != before[start:]).all()


def test_redrawn_histories_keep_an_edge_that_is_there_every_day():
    moved = np.random.default_rng(0).normal(0, 0.02, 300)
    assert redrawn_edges(moved, 0.1 * moved) == pytest.approx(10)      # always 10% closer

    # a forecast made of noise must not beat naive
    noise = np.random.default_rng(1).normal(0, 0.02, 300)
    assert np.mean(redrawn_edges(moved, noise) > 0) < 0.05


def test_luck_test_finds_a_real_signal_but_not_noise():
    noise = made_up_features()
    signal = noise.copy()
    signal["ret_1d"] = 0.5 * signal[TARGET] + signal["ret_1d"]

    def chance(df):
        real = edges(df, walk_forward(df, make_lgbm, [2025]))[0]
        return chance_of_luck(real, [lucky_world(df, make_lgbm, [2025], seed)[0]
                                     for seed in range(19)])

    assert chance(signal) == pytest.approx(1 / 20)      # better than all 19 lucky worlds
    assert chance(noise) > 0.05


def test_both_ranges_hold_as_often_as_they_should():
    move = np.random.default_rng(0).normal(0, 0.01, 1500)
    price = np.exp(move.cumsum())
    moved = np.append(price[HORIZON:] / price[:-HORIZON] - 1, [np.nan] * HORIZON)

    result = compare_ranges(moved, np.zeros(1500), np.full(1500, 0.01), move, 0.8, 250).mean()

    assert result["paths_held"] == pytest.approx(0.8, abs=0.05)
    assert result["current_held"] == pytest.approx(0.8, abs=0.05)


def test_late_clues_only_use_values_already_published():
    days = pd.bdate_range("2025-01-06", periods=20)      # starts on a Monday
    df = pd.DataFrame({"date": days, "real_yield_10y": np.arange(20.0),
                       "dollar_index": 100 + np.arange(20.0) ** 2, "dollar_chg": 9.0,
                       "dollar_5d": 9.0, "yield_chg": 9.0, "real_yield_chg": 9.0,
                       "real_yield": 9.0, "ry_5d": 9.0})
    dollar = df["dollar_index"]
    late = late_clues(df)

    friday = 14                                           # third Friday, newest dollar is row 9
    assert late.loc[friday, "real_yield"] == 13           # yesterday's yield
    assert late.loc[friday, "ry_5d"] == 13 - 9
    assert late.loc[friday, "dollar_chg"] == 0
    assert late.loc[friday, "dollar_5d"] == 0
    monday = 10
    assert late.loc[monday, "dollar_5d"] == pytest.approx(dollar[9] / dollar[5] - 1)

    # changing values that were not published yet must change nothing
    future = df.copy()
    future.loc[friday:, "real_yield_10y"] = 99.0
    future.loc[10:, "dollar_index"] = 999.0
    pd.testing.assert_series_equal(late_clues(future).loc[friday, late.columns[3:]],
                                   late.loc[friday, late.columns[3:]])


@pytest.mark.parametrize("script", ["train_lgbm.py", "challenger.py"])
def test_evaluation_uses_the_real_lightgbm_settings(script):
    tree = ast.parse((ROOT / "training" / script).read_text(encoding="utf-8"))
    used = [{k.arg: ast.literal_eval(k.value) for k in node.keywords}
            for node in ast.walk(tree) if isinstance(node, ast.Call)
            and getattr(node.func, "attr", "") == "LGBMRegressor"]
    assert used == [LGBM_SETTINGS]


@pytest.mark.parametrize("script, options, expected, standard", [
    ("monte_carlo.py", ["--worlds", "2"], ["Luck test, 2 worlds", "aim 80%:  paths held"],
     ["accuracy", "price_range"]),
    ("sensitivity.py", [], ["learning_rate=0.1", "late values in the forecast", "250 days: held"],
     ["settings"]),
    ("monte_carlo.py", ["--worlds", "3"], ["Luck test, 3 worlds"], [])])
def test_scripts_run_and_leave_the_database_alone(project, script, options, expected, standard):
    project.run("ingestion/build_dataset.py")
    project.run("features/build_features.py")
    before = Path(project.db).read_bytes()
    results = project.path / "evaluation" / "results.json"
    old = json.loads(results.read_text())["gold"]
    if standard:       # pretend that 2024 and 2 worlds are the standard settings
        for name, a, b in [("walk_forward.py", "FIRST_YEAR = 2012", "FIRST_YEAR = 2024"),
                           ("monte_carlo.py", "default=60", "default=2")]:
            file = project.path / "evaluation" / name
            file.write_text(file.read_text(encoding="utf-8").replace(a, b), encoding="utf-8")

    out = project.run(f"evaluation/{script}", "--first-year", "2024", "--jobs", "2", *options).stdout

    for text in expected:
        assert text in out
    assert Path(project.db).read_bytes() == before
    new = json.loads(results.read_text())["gold"]
    assert {name for name in old if old[name] != new[name]} == set(standard)   # only standard runs are saved
    for name in standard:
        assert new[name].keys() == old[name].keys()
        assert new[name]["data_until"] == "2025-12-31"
