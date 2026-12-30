"""The check of a new commodity. TEST DATA only: made-up prices and a stub instead of Yahoo."""
import duckdb
import numpy as np
import pandas as pd
import pytest

from common import HORIZON
from evaluation.check_commodity import big_moves, compare_widths, suggest_error_limit, suggest_move_limit
from tests.test_daily_run import add_silver, raw, yahoo


def prices(*moves):
    return pd.Series(100 * np.cumprod([1, *(1 + m for m in moves)]), pd.bdate_range("2026-01-05", periods=len(moves) + 1))


def test_big_moves_and_the_fund():
    table = big_moves(prices(0.12, -0.31, 0.01, 0.2, 0.15), prices(0.06, -0.2, 0.01, -0.2, 0.05), number=4)
    assert [round(m, 2) for m in table["move"]] == [-0.31, 0.2, 0.15, 0.12]      # biggest first
    assert list(table["confirmed"]) == [True, False, False, True]                # same way, and at least half as much
    assert not big_moves(prices(0.12), pd.Series(dtype=float, index=pd.DatetimeIndex([])))["confirmed"].any()


@pytest.mark.parametrize("moves, limit", [
    ([0.05, -0.09], 0.10), ([0.12, 0.01], 0.10), ([0.12, -0.12], 0.15), ([0.12, -0.13, 0.16, 0.31], 0.20), ([0.4, -0.5], None)])
def test_move_limit_is_the_lowest_one_passed_on_one_day_at_most(moves, limit):
    assert suggest_move_limit(pd.Series(moves))[0] == limit


def test_error_limit_is_the_lowest_whole_percent_passed_on_a_tenth_of_the_days():
    errors = [0.025] * 90 + [0.055] * 10
    assert suggest_error_limit(errors, 1) == (0.03, {0.01: 1.0, 0.02: 1.0, 0.03: 0.1})
    assert suggest_error_limit(errors + [0.055], 1)[0] == 0.06                    # 11 of 101 days is too often
    assert suggest_error_limit([0.0, 0.06, 0.0, 0.06], 2)[0] == 0.03              # it is the average that counts


def test_widths_use_only_answers_known_that_day():
    rng = np.random.default_rng(0)
    moved, vol = rng.normal(0, 0.02, 60), np.full(60, 0.01)
    result = compare_widths(moved, moved * 0, vol, 0.8, 20)
    assert len(result) == 60 - 20 - HORIZON
    first = np.quantile(np.abs(moved[1:21]), 0.8)                                 # day 25: answers up to day 20
    assert result.loc[0, ["width", "fixed_width"]].tolist() == pytest.approx([first, first])
    miss = abs(moved[25])
    assert result.loc[0, "score"] == pytest.approx(2 * first + 10 * max(0, miss - first))
    assert bool(result.loc[0, "held"]) == (miss <= first)


def test_a_commodity_can_be_checked_before_it_is_switched_on(project):
    add_silver(project)
    settings = project.path / "configs/settings.yaml"
    settings.write_text(settings.read_text(encoding="utf-8").replace("  - silver\n", ""), encoding="utf-8")
    gold = raw(project)
    silver = pd.Series(25 * np.exp(np.random.default_rng(1).normal(0, 0.015, len(gold)).cumsum()), gold.index)
    silver.iloc[500:] *= 1.5
    silver.iloc[1000] = -1
    yahoo(project, "SI=F", silver.drop(silver.index[700:710]))
    yahoo(project, "SLV", silver / 10)
    project.run("predictions/create_log.py")
    logs = "SELECT COUNT(*) FROM prediction_log", "SELECT COUNT(*) FROM monitor_log", "SELECT COUNT(*) FROM forecast_range"

    out = project.run("evaluation/check_commodity.py", "--first-year", "2023", "--jobs", "2", commodity="silver", check=False)
    assert "silver price <= 0" in out.stderr                    # wrong prices are found first

    silver.iloc[1000] = silver.iloc[999]
    yahoo(project, "SI=F", silver.drop(silver.index[700:710]))
    (project.path / "data/raw/silver.csv").unlink()
    results = (project.path / "evaluation/results.json").read_bytes()
    out = project.run("evaluation/check_commodity.py", "--first-year", "2023", "--jobs", "2", commodity="silver").stdout

    assert f"{silver.index[500].date()}   +" in out and "confirmed" in out
    assert "gaps longer than 5 days: 1\n    17 days before" in out
    for text in ("2. Accuracy", "in use       held", "fixed width  held", "10%: 2  15%: 1", "max_daily_move: 0.15. The config has 0.2", "retrain_threshold: 0."):
        assert text in out
    with duckdb.connect(project.db, read_only=True) as con:
        assert [con.execute(sql).fetchone()[0] for sql in logs] == [0, 0, 0]
    assert (project.path / "evaluation/results.json").read_bytes() == results
