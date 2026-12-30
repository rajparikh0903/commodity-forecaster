"""Each test works on a throwaway copy of the project with made-up prices.

No internet, no API key and no real database are needed.
"""
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
CODE = ["configs", "ingestion", "features", "training", "predictions",
        "monitoring", "registry", "scripts", "evaluation", "pipelines"]
FOR_EVERY_COMMODITY = ["predictions/create_log.py", "scripts/state.py", "scripts/sync.py", "scripts/copy_old_results.py"]


class Project:
    def __init__(self, path):
        self.path = path
        self.db = str(path / "data" / "duckdb" / "commodities.duckdb")

    def run(self, script, *args, check=True, commodity="gold"):
        """Run a script the same way you would type it in the terminal."""
        if commodity and script not in FOR_EVERY_COMMODITY:
            args = (*args, "--commodity", commodity)
        result = subprocess.run(
            [sys.executable, script, *args], cwd=self.path,
            capture_output=True, text=True, encoding="utf-8",
            env={**os.environ, "PYTHONUTF8": "1",
                 "GITHUB_ACTIONS": ""})   # tests must never open real issues
        if check:
            assert result.returncode == 0, result.stderr
        return result


def make_raw_data(folder):
    """Random but repeatable prices, shaped like the downloaded files."""
    rng = np.random.default_rng(0)
    days = pd.bdate_range("2018-01-01", "2025-12-31")
    n = len(days)
    walk = lambda start, step: start + rng.normal(0, step, n).cumsum()
    gold = 1500 * np.exp(rng.normal(0, 0.008, n).cumsum())
    pd.DataFrame({"Close": gold}, index=days).to_csv(folder / "gold.csv")
    pd.DataFrame({"Close": 80 + rng.normal(0, 0.3, n)}, index=days).to_csv(folder / "usdinr.csv")
    pd.DataFrame({"us_10y_yield": walk(3, 0.02), "real_yield_10y": walk(1, 0.02),
                  "dollar_index": walk(110, 0.2), "inflation_expect": walk(2, 0.01),
                  "cpi": walk(250, 0.1)}, index=days).to_csv(folder / "fred.csv")


def only_gold(configs):
    """The tests say themselves when there is a second commodity, whatever runs live."""
    settings = configs / "settings.yaml"
    text, n = re.subn(r"(?m)^active_commodities:\n(  - \w+\n)+", "active_commodities:\n  - gold\n", settings.read_text(encoding="utf-8"))
    assert n == 1
    settings.write_text(text, encoding="utf-8")
    for file in (configs / "commodities").glob("*.yaml"):
        if file.stem != "gold":
            file.unlink()


def make_code(path):
    """The project's code without any data."""
    for name in CODE:
        shutil.copytree(ROOT / name, path / name,
                        ignore=shutil.ignore_patterns("__pycache__", "reports"))
    for name in ("common.py", "commodities.py"):
        shutil.copy(ROOT / name, path)
    only_gold(path / "configs")
    return Project(path)


def make_project(path):
    project = make_code(path)
    for folder in ["data/raw", "data/duckdb", "monitoring/reports", "models"]:
        (path / folder).mkdir(parents=True, exist_ok=True)
    make_raw_data(path / "data" / "raw")
    return project


@pytest.fixture
def project(tmp_path):
    return make_project(tmp_path)
