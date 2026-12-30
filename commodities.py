"""What differs between commodities, read from configs/commodities/ and checked."""
import argparse
import re
from dataclasses import MISSING, dataclass, fields
from datetime import date
from pathlib import Path

import yaml

from common import HORIZON

CONFIGS = Path(__file__).resolve().parent / "configs"
MAIN_MODELS = ("naive", "lgbm", "ensemble")
TAKEN = ("usdinr", "fred")          # these files in data/raw/ hold the inputs


class ConfigError(ValueError):
    """A config file cannot be used. The message says what to change."""


@dataclass(frozen=True)
class Commodity:
    name: str                       # also the start of its table, file and model names
    display_name: str
    ticker: str                     # on Yahoo Finance
    check_ticker: str               # fund used to confirm a very big move
    currency: str
    unit: str
    main_model: str                 # the forecast that is shown first
    max_daily_move: float           # a bigger move must be confirmed
    retrain_threshold: float        # alarm when the average error goes above this
    accepted_moves: tuple = ()      # days approved by hand
    trial: bool = False             # runs every day, but hidden

    @property
    def daily_table(self):
        return f"{self.name}_daily"

    @property
    def features_table(self):
        return f"{self.name}_features"

    @property
    def raw_path(self):
        return f"data/raw/{self.name}.csv"

    @property
    def check_path(self):           # the fund's prices, only there after a very big move
        return f"data/raw/{self.name}.check.csv"

    @property
    def model_name(self):           # MLflow model and experiment name
        return f"{self.name}_{HORIZON}d"

    @property
    def ensemble_name(self):        # runs next to the champion
        return f"{self.model_name}_ensemble"

    @property
    def volatility_name(self):      # sets the width of the price range
        return f"{self.model_name}_volatility"


def check(values, file):
    """The problem with a config file's values, or None."""
    known = {f.name: f for f in fields(Commodity)}
    missing = [n for n, f in known.items() if f.default is MISSING and n not in values]
    unknown = [str(n) for n in values if n not in known]
    if missing or unknown:
        return "; ".join([f"{n} is missing" for n in missing] + [f"{n} is not a known field" for n in unknown])
    for n, f in known.items():
        if f.type is str and not (isinstance(values[n], str) and values[n].strip()):
            return f"{n} must be a text"
        if f.type is float and not (type(values[n]) in (int, float) and 0 < values[n] < 1):
            return f"{n} must be between 0 and 1, such as 0.05 for 5%"
    if values["name"] != file.stem:
        return f"name is {values['name']}, but the file is called {file.name}"
    if not re.fullmatch(r"[a-z][a-z0-9_]*", values["name"]) or values["name"] in TAKEN:
        return f"{values['name']} cannot be used as a name. Use a-z, 0-9 and _, and not {' or '.join(TAKEN)}"
    if values["main_model"] not in MAIN_MODELS:
        return f"main_model must be one of {', '.join(MAIN_MODELS)}"
    if not isinstance(values.get("trial", False), bool):
        return "trial must be true or false"
    moves = values.get("accepted_moves", [])
    if not isinstance(moves, list) or not all(type(day) is date for day in moves):
        return "accepted_moves must be a list of days, such as [2026-01-30]"
    return None


def load(name):
    """Read and check one commodity's file."""
    file = CONFIGS / "commodities" / f"{name}.yaml"
    known = sorted(f.stem for f in file.parent.glob("*.yaml"))
    if name not in known:
        raise ConfigError(f"there is no commodity called {name}. Known: {', '.join(known)}")
    values = yaml.safe_load(file.read_text(encoding="utf-8"))
    problem = check(values, file) if isinstance(values, dict) else "it has no fields"
    if problem:
        raise ConfigError(f"{file.name}: {problem}")
    return Commodity(**{**values, "accepted_moves": tuple(values.get("accepted_moves", ()))})


def active():
    """Every commodity that runs each day, in the order of settings.yaml. The first is the default."""
    names = yaml.safe_load((CONFIGS / "settings.yaml").read_text(encoding="utf-8")).get("active_commodities")
    if not names or len(set(names)) != len(names):
        raise ConfigError("settings.yaml: active_commodities must list each commodity once, and at least one")
    return [load(name) for name in names]


def arguments(text):
    """Command line options with a required --commodity, which becomes a Commodity."""
    def commodity(name):
        try:
            return load(name)
        except ConfigError as problem:
            raise argparse.ArgumentTypeError(str(problem)) from None

    parser = argparse.ArgumentParser(description=text, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--commodity", type=commodity, required=True, metavar="NAME", help="such as gold")
    return parser
