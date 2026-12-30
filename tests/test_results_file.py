"""evaluation/results.json feeds the assistant and the dashboard. The README must say the same."""
import json
import re
from pathlib import Path

import pandas as pd
import pytest

from commodities import load
from evaluation import results

ROOT = Path(__file__).resolve().parents[1]
GOLD = json.loads((ROOT / "evaluation" / "results.json").read_text(encoding="utf-8"))["gold"]
README = (ROOT / "README.md").read_text(encoding="utf-8")


def cells(start):
    """The cells of the README's table row that starts with this text."""
    line = next(line for line in README.splitlines() if line.startswith(f"| {start} |"))
    return [cell.strip(" *") for cell in line.strip("|").split("|")][1:]


def test_every_section_has_its_dates():
    assert set(GOLD) == {"accuracy", "price_range", "settings", "retraining"}
    for section in GOLD.values():
        assert re.fullmatch(r"20\d\d-\d\d-\d\d", section["data_until"])
        assert re.fullmatch(r"20\d\d-\d\d-\d\d", section["written_on"])


@pytest.mark.parametrize("row, field, form", [
    ("Edge, {}", "edge_percent", "{:+.1f}%"),
    ("Beats naive in 10,000 redrawn histories, {}", "beats_naive_percent", "{}%"),
    ("Chance of an edge this good by luck, {}", "luck_percent", "{}%")])
def test_the_accuracy_table_matches(row, field, form):
    for first in (2012, 2024):
        ours = {r["model"]: r for r in GOLD["accuracy"]["results"] if r["first_year"] == first}
        assert cells(row.format(f"{first} to {ours['lgbm']['last_year']}")) == [
            form.format(ours[model][field]) for model in ("lgbm", "ensemble")]


def test_the_sentences_match():
    accuracy, settings, price_range = GOLD["accuracy"], GOLD["settings"], GOLD["price_range"]
    assert f"in {accuracy['lgbm_years_lost']} of {accuracy['years']} years" in README
    assert "between {lowest_edge_percent}% and {highest_edge_percent}%".format(**settings["lgbm"]) in README
    assert "between +{lowest_edge_percent}% and +{highest_edge_percent}%".format(**settings["ensemble"]) in README
    assert f"price range held {price_range['held_percent']}% of the time" in README
    assert f"price paths held {price_range['simulated_held_percent']}%" in README


def test_the_retraining_table_matches():
    names = {("never", None): "Never", ("monthly", None): "Monthly",
             ("drift", 20): "On drift, at least 20 trading days apart",
             ("error", 20): "On error, at least 20 trading days apart",
             ("drift or error", 20): "On drift or error, at least 20 trading days apart (**used now**)",
             ("drift or error", 1): "On drift or error, any day (used before)"}
    rules = GOLD["retraining"]["rules"]
    assert {(r["rule"], r["wait_days"]) for r in rules} == set(names)
    for r in rules:
        assert cells(names[r["rule"], r["wait_days"]]) == [f"{r['edge_percent']:+.1f}%", f"{r['retrains']:,}"]
    assert f"({GOLD['retraining']['days']:,} days)" in README


def test_saving_one_section_keeps_the_others(tmp_path, monkeypatch):
    monkeypatch.setattr(results, "PATH", tmp_path / "results.json")
    df = pd.DataFrame({"date": pd.to_datetime(["2026-12-17", "2026-12-18"])})
    results.save(load("gold"), "a", df, {"x": 1})
    results.save(load("gold"), "b", df, {"x": 2})
    results.save(load("gold"), "a", df, {"x": 3})
    saved = json.loads(results.PATH.read_text())["gold"]
    assert (saved["a"]["x"], saved["b"]["x"], saved["a"]["data_until"]) == (3, 2, "2026-12-18")
