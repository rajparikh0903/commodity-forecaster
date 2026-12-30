"""The assistant's statistics against the file that the dashboard's tests read too."""
import json
import math
from datetime import date
from pathlib import Path

import pytest

from api import stats

SHARED = json.loads((Path(__file__).parent / "fixtures" / "track_record.json").read_text(encoding="utf-8"))["cases"]
near = lambda value: pytest.approx(value, abs=1e-4)


def forecasts(rows):
    return [{"made_on": date.fromisoformat(day), "naive": naive, "lgbm": lgbm, "ensemble": None, "actual": actual}
            for day, naive, lgbm, actual in rows]


@pytest.mark.parametrize("name", SHARED)
def test_shared_file(name):
    settled, expected = forecasts(SHARED[name]["forecasts"]), SHARED[name]["expected"]
    lead, misses = stats.advantage(settled), stats.average_misses(settled)
    assert stats.verdict(lead) == expected["verdict"]
    if not settled:
        assert lead is None and misses is None and stats.monthly_misses(settled) == []
        assert stats.direction(settled) == {"count": 0, "right": 0, "constant": None}
        return
    assert misses == {
        "count": expected["count"], "lgbm": near(expected["average_miss"]["lgbm"]), "naive": near(expected["average_miss"]["naive"]),
        "lgbm_percent": near(expected["average_miss_percent"]["lgbm"]),
        "naive_percent": near(expected["average_miss_percent"]["naive"]),
        "lgbm_closer": expected["lgbm_closer"], "ties": expected["ties"]}
    assert [[m["month"], m["count"], near(m["lgbm"]), near(m["naive"])] for m in stats.monthly_misses(settled)] == expected["months"]
    assert stats.direction(settled) == {**expected["direction"], "constant": tuple(expected["direction"]["constant"])}
    assert lead["average"] == near(expected["advantage"])
    if expected["interval"] is None:
        assert lead["interval"] is None
    else:
        assert lead["interval"] == pytest.approx(expected["interval"], abs=1e-3)


def test_leads_that_swing_back_and_forth_never_give_nan():
    settled = forecasts([["2026-01-05", 100, 103 if i % 2 else 101, 101 if i % 2 else 103] for i in range(60)])
    low, high = stats.advantage(settled)["interval"]
    assert math.isfinite(low) and low <= high


def test_t95_agrees_with_the_printed_table():
    assert [round(stats.t95(n), 4) for n in (29, 77, 1000)] == [2.0452, 1.9913, 1.9623]


def test_cents_rounds_like_the_dashboard():
    assert [stats.cents(v) for v in (0.125, -0.125, 2.5, -94.304)] == [0.13, -0.12, 2.5, -94.3]
