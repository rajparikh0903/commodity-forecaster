"""The config of each commodity, and how scripts receive it."""
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest
import yaml

import commodities
from commodities import ConfigError, active, load

ROOT = Path(__file__).resolve().parents[1]
GOLD = yaml.safe_load((ROOT / "configs" / "commodities" / "gold.yaml").read_text(encoding="utf-8"))
SCRIPTS = [p.relative_to(ROOT).as_posix() for folder in ("ingestion", "features", "training", "predictions", "monitoring", "registry", "evaluation")
           for p in sorted((ROOT / folder).glob("*.py")) if "arguments(" in p.read_text(encoding="utf-8")
           or "options(" in p.read_text(encoding="utf-8")]


@pytest.fixture
def configs(tmp_path, monkeypatch):
    """Writes config files into a throwaway folder. Returns a function that writes one and loads it."""
    (tmp_path / "commodities").mkdir()
    monkeypatch.setattr(commodities, "CONFIGS", tmp_path)

    def write(file="copper", **changes):
        values = {k: v for k, v in {**GOLD, "name": file, **changes}.items() if v != "leave out"}
        (tmp_path / "commodities" / f"{file}.yaml").write_text(yaml.safe_dump(values), encoding="utf-8")
        return load(file)
    return write


def test_gold_keeps_its_names_and_limits():
    gold = load("gold")
    assert (gold.model_name, gold.ensemble_name, gold.volatility_name) == ("gold_5d", "gold_5d_ensemble", "gold_5d_volatility")
    assert (gold.daily_table, gold.features_table, gold.raw_path) == ("gold_daily", "gold_features", "data/raw/gold.csv")
    assert (gold.main_model, gold.max_daily_move, gold.retrain_threshold, gold.ticker, gold.trial) == ("lgbm", 0.1, 0.03, "GC=F", False)


def test_every_config_file_in_the_project_can_be_loaded():
    names = {f.stem for f in (ROOT / "configs" / "commodities").glob("*.yaml")}
    assert {load(name).name for name in names} == names
    assert {c.name for c in active()} <= names
    assert active()[0].name == "gold"


def test_optional_fields(configs):
    assert (configs(accepted_moves="leave out").accepted_moves, configs().trial) == ((), False)
    copper = configs(accepted_moves=[date(2026, 1, 30)], trial=True, main_model="naive")
    assert (copper.accepted_moves, copper.trial, copper.daily_table) == ((date(2026, 1, 30),), True, "copper_daily")


@pytest.mark.parametrize("changes, message", [
    ({"unit": "leave out"}, "unit is missing"), ({"colour": "red"}, "colour is not a known field"),
    ({"name": "gold"}, "name is gold, but the file is called copper.yaml"), ({"ticker": 5}, "ticker must be a text"), ({"unit": " "}, "unit must be a text"),
    ({"max_daily_move": 20}, "max_daily_move must be between 0 and 1"), ({"retrain_threshold": 0}, "between 0 and 1"),
    ({"retrain_threshold": "3%"}, "between 0 and 1"), ({"retrain_threshold": True}, "between 0 and 1"),
    ({"main_model": "arima"}, "main_model must be one of naive, lgbm, ensemble"), ({"trial": "yes please"}, "trial must be true or false"),
    ({"accepted_moves": ["30 January"]}, "accepted_moves must be a list of days"), ({"accepted_moves": None}, "accepted_moves must be a list")])
def test_a_wrong_config_says_what_is_wrong(configs, changes, message):
    with pytest.raises(ConfigError, match=message):
        configs(**changes)


@pytest.mark.parametrize("name", ["usdinr", "fred", "Copper", "crude-oil", "1st", "x; drop table"])
def test_names_that_cannot_be_used(configs, name):
    with pytest.raises(ConfigError, match="cannot be used as a name"):
        configs(name)


def test_an_empty_file_and_an_unknown_name(configs, tmp_path):
    configs("copper")
    with pytest.raises(ConfigError, match="no commodity called zinc. Known: copper"):
        load("zinc")
    (tmp_path / "commodities" / "zinc.yaml").write_text("")
    with pytest.raises(ConfigError, match="no fields"):
        load("zinc")


@pytest.mark.parametrize("names", [None, [], ["copper", "copper"]])
def test_the_list_of_active_commodities(configs, tmp_path, names):
    configs("copper")
    (tmp_path / "settings.yaml").write_text(yaml.safe_dump({"active_commodities": names}))
    with pytest.raises(ConfigError, match="active_commodities"):
        active()


def run(script, *args):
    return subprocess.run([sys.executable, script, *args], cwd=ROOT, capture_output=True, text=True)


@pytest.mark.parametrize("script", [s for s in SCRIPTS if s != "evaluation/walk_forward.py"])
def test_leaving_out_the_commodity_is_an_error(script):
    result = run(script)
    assert result.returncode == 2 and "--commodity" in result.stderr


def test_a_mistyped_commodity_is_an_error():
    result = run("predictions/scoreboard.py", "--commodity", "glod")
    assert result.returncode == 2 and re.search("no commodity called glod. Known: .*gold", result.stderr)


@pytest.mark.parametrize("name", ["silver", "crude_oil"])
def test_the_example_files_can_be_used(name):
    example = commodities.CONFIGS / "commodities" / f"{name}.yaml.example"
    values = yaml.safe_load(example.read_text(encoding="utf-8"))
    assert commodities.check(values, example.with_suffix("")) is None
    assert values["trial"] is True and values["main_model"] == "naive"
