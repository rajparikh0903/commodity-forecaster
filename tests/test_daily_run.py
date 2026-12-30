"""The daily run for several commodities. TEST DATA only: made-up prices, a stub instead of Yahoo,
and a fake GitHub. Nothing here uses the internet."""
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import duckdb
import mlflow
import numpy as np
import pandas as pd
import pytest
import yaml

from commodities import load
from monitoring import notify
from predictions.create_log import prepare as create_tables
from tests.conftest import ROOT, make_project

STUB = '''"""Stands in for yfinance: reads yahoo/<ticker>.csv and notes what was asked for."""
import pandas as pd
def download(ticker, start, **options):
    with open("yahoo/asked.txt", "a") as f:
        f.write(f"{ticker} {start}\\n")
    try:
        df = pd.read_csv(f"yahoo/{ticker}.csv", index_col=0, parse_dates=True)
    except FileNotFoundError:
        return pd.DataFrame()
    return df[df.index >= start]
'''


def yahoo(project, ticker, prices):
    (project.path / "yahoo").mkdir(exist_ok=True)
    (project.path / "yfinance.py").write_text(STUB)          # found before the real package
    prices.to_frame("Close").to_csv(project.path / "yahoo" / f"{ticker}.csv")


def asked(project):
    return [line.split()[0] for line in (project.path / "yahoo" / "asked.txt").read_text().splitlines()]


def raw(project, name="gold"):
    return pd.read_csv(project.path / f"data/raw/{name}.csv", index_col=0, parse_dates=True)["Close"]


def add_silver(project):
    """A second commodity, from a config file and the settings only."""
    configs = project.path / "configs"
    gold = yaml.safe_load((configs / "commodities/gold.yaml").read_text(encoding="utf-8"))
    (configs / "commodities/silver.yaml").write_text(yaml.safe_dump({
        **gold, "name": "silver", "display_name": "Silver", "ticker": "SI=F", "check_ticker": "SLV", "main_model": "naive",
        "max_daily_move": 0.2, "retrain_threshold": 0.06, "trial": True}))
    settings = (configs / "settings.yaml").read_text(encoding="utf-8")
    (configs / "settings.yaml").write_text(settings.replace("  - gold\n", "  - gold\n  - silver\n"), encoding="utf-8")


def rows(project, sql, *values):
    with duckdb.connect(project.db, read_only=True) as con:
        return con.execute(sql, list(values)).fetchall()


# --- Prices ---

def test_the_last_20_days_are_downloaded_again(project):
    old = raw(project)
    corrected = old.copy()
    corrected.iloc[-10] *= 1.01                    # Yahoo corrected a price from two weeks ago
    yahoo(project, "GC=F", corrected)
    project.run("ingestion/fetch_prices.py")
    new = raw(project)
    assert len(new) == len(old) and new.iloc[-10] == pytest.approx(corrected.iloc[-10])
    assert asked(project) == ["GC=F"]              # no big move, so the fund is not needed


def test_nothing_downloaded_keeps_the_old_file(project):
    before = raw(project)
    yahoo(project, "OTHER", before)
    assert "No data downloaded for GC=F" in project.run("ingestion/fetch_prices.py", check=False).stderr
    assert raw(project).equals(before)


@pytest.mark.parametrize("fund_move, accepted", [(0.12, True), (0.08, True), (0.05, False), (-0.12, False), (None, False)])
def test_a_very_big_move_needs_the_fund(project, fund_move, accepted):
    prices = raw(project)
    prices.iloc[-3:] *= 1.15
    yahoo(project, "GC=F", prices)
    if fund_move is not None:
        fund = pd.Series(100.0, prices.index)
        fund.iloc[-3:] *= 1 + fund_move
        yahoo(project, "GLD", fund)
    project.run("ingestion/fetch_prices.py")
    assert asked(project) == ["GC=F", "GLD"]

    result = project.run("ingestion/build_dataset.py", check=False)

    assert (result.returncode == 0) == accepted
    assert ("accepted, GLD moved" if accepted else "GLD does not confirm it") in result.stdout + result.stderr
    if fund_move == 0.05:                          # the owner can still approve the day by hand
        config = project.path / "configs/commodities/gold.yaml"
        config.write_text(config.read_text(encoding="utf-8").replace("accepted_moves: []", f"accepted_moves: [{prices.index[-3].date()}]"), encoding="utf-8")
        assert "approved by hand" in project.run("ingestion/build_dataset.py").stdout


# --- Missed days ---

def test_missed_days_are_filled_in_late(project):
    for script in ("ingestion/build_dataset.py", "features/build_features.py", "predictions/create_log.py"):
        project.run(script)
    assert "first: champion is version 1" in project.run("training/challenger.py", "--if-missing").stdout
    assert "no first model needed" in project.run("training/challenger.py", "--if-missing").stdout
    assert rows(project, "SELECT commodity, outcome, champion_version FROM retrain_result") == [("gold", "first", 1)]
    assert rows(project, "SELECT COUNT(*) FROM retrain_log") == [(1,)]
    days = [d.date() for d, in rows(project, "SELECT date FROM gold_features ORDER BY date")]
    with duckdb.connect(project.db) as con:        # the last forecasts were made 12 and 4 trading days ago
        for day in (days[-13], days[-5]):
            for model in ("naive", "lgbm"):
                con.execute("INSERT INTO prediction_log (commodity, made_on, model, horizon, base_price, pred_price, source) "
                            "VALUES ('gold', ?, ?, 5, 1, 2, 'live')", [day, model])

    project.run("predictions/make_forecast.py")

    made = rows(project, "SELECT made_on, source, COUNT(*) FROM prediction_log GROUP BY ALL ORDER BY 1")
    late = {day for day, source, _ in made if source == "late"}
    assert late == set(days[-11:-1]) - {days[-5]}             # only the last 10, and not the day before
    assert {day for day, source, _ in made if source == "live"} == {days[-13], days[-5], days[-1]}
    assert all(n == 2 for *_, n in made)                       # this model's data ends months before those days
    assert rows(project, "SELECT base_price FROM prediction_log WHERE made_on = ? AND model = 'lgbm'", days[-5]) == [(1,)]
    assert rows(project, "SELECT COUNT(*) FROM forecast_range") == [(0,)]
    versions = "SELECT DISTINCT model, model_version FROM prediction_log WHERE source = 'late' ORDER BY 1"
    assert rows(project, versions) == [("lgbm", 1), ("naive", None)]

    # a model that learned from later prices is not used: only no change is left
    mlflow.set_tracking_uri(f"sqlite:///{project.path}/mlflow.db")
    end = days.index(days[-9])                                 # its answers were known 5 days later, on days[-4]
    mlflow.MlflowClient().set_model_version_tag("gold_5d", "1", "train_end", str(days[end]))
    with duckdb.connect(project.db) as con:
        con.execute("DELETE FROM prediction_log WHERE source = 'late'")
    project.run("predictions/make_forecast.py")
    used = dict(rows(project, "SELECT made_on, COUNT(*) FROM prediction_log WHERE source = 'late' GROUP BY 1"))
    assert used == {day: 2 if day >= days[-4] else 1 for day in late}

    # late forecasts are scored, but the ensemble's trial counts live days only
    for script in ("predictions/fill_actuals.py", "monitoring/check_error.py"):
        project.run(script)
    assert rows(project, "SELECT COUNT(*) FROM prediction_log WHERE source = 'late' AND abs_error IS NOT NULL")[0][0] > 0
    assert "ensemble trial: 0 of" in project.run("predictions/scoreboard.py").stdout


# --- Old models ---

def test_old_models_are_deleted_with_their_files(project):
    script = '''
import sys; sys.path.insert(0, ".")
import mlflow, numpy as np
from sklearn.linear_model import LinearRegression
from common import TRACKING_URI
from training.ensemble import save_model
mlflow.set_tracking_uri(TRACKING_URI); mlflow.set_experiment("gold_5d")
model = LinearRegression().fit(np.zeros((3, 1)), [1, 2, 3])
for _ in range(5):
    with mlflow.start_run():
        save_model(model, "gold_5d_ensemble", {})
save_model(model, "gold_5d_volatility", {})
save_model(model, "silver_5d_ensemble", {})
mlflow.MlflowClient().set_registered_model_alias("gold_5d_ensemble", "champion", "1")
'''
    subprocess.run([sys.executable, "-c", script], cwd=project.path, check=True, capture_output=True)
    folders = lambda: len(list(project.path.glob("mlruns/*/models/m-*")))
    assert folders() == 7

    result = project.run("training/delete_old_models.py").stdout

    assert "deleted gold_5d_ensemble version 2" in result and result.count("version") == 1     # 1 is in use, 3 to 5 are the newest
    assert folders() == 6
    assert "no old models to delete" in project.run("training/delete_old_models.py").stdout
    check = 'import mlflow; mlflow.set_tracking_uri("sqlite:///mlflow.db"); [mlflow.sklearn.load_model(f"models:/gold_5d_ensemble/{v}") for v in (1, 3, 4, 5)]'
    subprocess.run([sys.executable, "-c", check], cwd=project.path, check=True, capture_output=True)


# --- Alarm messages ---

class GitHub:
    """Keeps issues the way GitHub does, and the calls that were made."""
    def __init__(self):
        self.issues, self.calls = [], []

    def __call__(self, path, data=None, method=None):
        if data is None:
            return [i for i in self.issues if i["state"] == "open"]
        self.calls.append((path, data))
        if path == "issues":
            self.issues.append({"number": len(self.issues) + 1, "state": "open", "title": data["title"]})
        elif method == "PATCH":
            self.issues[int(path.split("/")[1]) - 1].update(data)


def test_an_alarm_opens_one_issue_and_closes_it(tmp_path, monkeypatch):
    fake = GitHub()
    monkeypatch.setattr(notify, "github", fake)
    monkeypatch.setattr(notify, "DB_PATH", str(tmp_path / "db"))
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_TOKEN", "fake")
    gold = load("gold")
    silver = type(gold)(**{**vars(gold), "name": "silver", "display_name": "Silver"})

    monkeypatch.setattr("commodities.load", {"gold": gold, "silver": silver}.__getitem__)

    def day(gold_alarm, silver_alarm, outcome=None):
        with duckdb.connect(str(tmp_path / "db")) as con:
            create_tables(con, [gold, silver])
            for c, alarm in ((gold, gold_alarm), (silver, silver_alarm)):
                con.execute(f"CREATE OR REPLACE TABLE {c.features_table} AS SELECT DATE '2026-12-22' AS date")
                if alarm is not None:
                    con.execute("INSERT INTO monitor_log VALUES (?, current_date, 7, 5, ?)", [c.name, alarm])
            if outcome:
                con.execute("INSERT INTO retrain_result (run_id, commodity, data_day, outcome) VALUES ('a', 'silver', '2026-12-22', ?)", [outcome])
        fake.calls.clear()
        for name in ("gold", "silver"):
            monkeypatch.setattr(sys, "argv", ["notify.py", "--commodity", name])
            notify.main()
        return fake.calls.copy()

    assert day(False, False) == []
    (path, issue), = day(False, True, "rejected")
    assert (path, issue["title"], issue["labels"]) == ("issues", "Model alarm: Silver", ["alarm"])
    assert issue["body"] == "Error alarm: LightGBM 7.00%, naive 5.00%.\nA new model was trained, but it was not better, so the old one stays."
    assert day(False, True) == []                              # still on: no second message
    assert [i["title"] for _, i in day(True, True)] == ["Model alarm: Gold"]     # silver's open issue does not hide gold's
    ended = day(True, False)
    assert [path for path, _ in ended] == ["issues/1/comments", "issues/1"] and "has ended" in ended[0][1]["body"]
    assert [i["state"] for i in fake.issues] == ["closed", "open"]
    assert day(True, False) == []
    assert [i["title"] for _, i in day(True, True)] == ["Model alarm: Silver"]   # a new alarm is a new issue
    with duckdb.connect(str(tmp_path / "db")) as con:
        con.execute("DELETE FROM monitor_log")
    assert day(None, None) == []                               # nothing checked today: do not say that it ended


# --- The whole run ---

def daily_run(project):
    """The flow as the workflow starts it, with stubs for the shared downloads."""
    for name in ("fetch_usdinr.py", "fetch_fred.py"):
        (project.path / "ingestion" / name).write_text("print('made-up data')")
    output = project.path / "output.txt"
    output.write_text("")
    result = subprocess.run([sys.executable, "-c", "from pipelines.daily_ingest import daily_ingest; daily_ingest()"], cwd=project.path,
                            capture_output=True, text=True, encoding="utf-8",
                            env={**os.environ, "PYTHONUTF8": "1", "GITHUB_ACTIONS": "", "GITHUB_OUTPUT": str(output),
                                 "PREFECT_HOME": str(project.path / "prefect"), "PREFECT_SERVER_ANALYTICS_ENABLED": "false"})
    return result, output.read_text()


def gold_rows(project):
    """Everything saved about gold. A model's own id and the day of the check are left out."""
    with duckdb.connect(project.db, read_only=True) as con:
        out = {t: con.execute(f"SELECT * FROM {t} ORDER BY ALL").fetchall() for t in ("gold_daily", "gold_features")}
        for t in ("prediction_log", "forecast_range", "retrain_log", "monitor_log", "drift_log", "drift_detail"):
            out[t] = con.execute(f"SELECT * FROM {t} WHERE commodity = 'gold' ORDER BY ALL").fetchall()
        out["retrain_result"] = con.execute("SELECT * EXCLUDE run_id FROM retrain_result WHERE commodity = 'gold' ORDER BY ALL").fetchall()
    return out


def test_the_daily_run_for_two_commodities(project, tmp_path_factory):
    alone = make_project(tmp_path_factory.mktemp("alone"))         # the same two days, with gold only
    add_silver(project)
    gold = raw(project)
    silver = 25 * np.exp(np.random.default_rng(1).normal(0, 0.015, len(gold)).cumsum())
    silver = pd.Series(silver, gold.index)
    yahoo(project, "GC=F", gold)
    yahoo(project, "SI=F", silver)

    yahoo(alone, "GC=F", gold)

    with ThreadPoolExecutor() as pool:
        without_silver = pool.submit(daily_run, alone)
        result, output = daily_run(project)
        assert without_silver.result()[0].returncode == 0

    assert result.returncode == 0, result.stderr[-3000:]
    assert output == ""
    models = {"naive", "lgbm", "ensemble"}
    for name in ("gold", "silver"):                            # a new commodity gets its first models by itself
        saved = rows(project, "SELECT made_on::VARCHAR, model, base_price, source FROM prediction_log WHERE commodity = ?", name)
        assert {model for _, model, *_ in saved} == models and len(saved) == 3
        assert {(day, source) for day, *_, source in saved} == {(str(gold.index[-1].date()), "live")}
        assert saved[0][2] == pytest.approx({"gold": gold, "silver": silver}[name].iloc[-1])
        low, high, n = rows(project, "SELECT low, high, COUNT(*) OVER () FROM forecast_range WHERE commodity = ? AND source = 'live'", name)[0]
        assert low < saved[0][2] < high and n == 1
        for table in ("monitor_log", "drift_log"):
            assert rows(project, f"SELECT COUNT(*) FROM {table} WHERE commodity = ?", name) == [(1,)]
    assert rows(project, "SELECT name, trial, active FROM commodities ORDER BY position") == [("gold", False, True), ("silver", True, True)]

    # the next day silver's price is wrong: gold still gets its forecast, and the workflow is told
    next_day = gold.index[-1] + pd.offsets.BDay()
    for each in (project, alone):
        yahoo(each, "GC=F", pd.concat([gold, pd.Series([gold.iloc[-1] * 1.001], [next_day])]))
    yahoo(project, "SI=F", pd.concat([silver, pd.Series([silver.iloc[-1] * 3], [next_day])]))
    with ThreadPoolExecutor() as pool:
        without_silver = pool.submit(daily_run, alone)
        result, output = daily_run(project)
        assert without_silver.result()[0].returncode == 0
    assert result.returncode == 0, result.stderr[-3000:]
    assert output == "failed=silver\n"
    assert gold_rows(project) == gold_rows(alone)              # silver changes nothing about gold
    assert rows(project, "SELECT commodity, MAX(made_on)::VARCHAR, COUNT(DISTINCT made_on) FROM prediction_log GROUP BY 1 ORDER BY 1") == [
        ("gold", str(next_day.date()), 2), ("silver", str(gold.index[-1].date()), 1)]

    # and when both are wrong the run fails, so nothing is saved
    yahoo(project, "GC=F", pd.concat([gold, pd.Series([gold.iloc[-1] * 3], [next_day])]))
    result, output = daily_run(project)
    assert result.returncode != 0 and "every commodity failed: gold, silver" in result.stderr
    assert output == ""


def test_the_workflow_reports_a_failed_commodity_after_saving():
    steps = yaml.safe_load((ROOT / ".github/workflows/daily.yml").read_text(encoding="utf-8"))["jobs"]["run"]["steps"]
    flow, save, report = steps[-3:]
    assert flow["id"] == "flow" and "daily_ingest()" in flow["run"]
    assert save["run"] == "python scripts/sync.py upload" and "if" not in save
    assert report["if"] == "steps.flow.outputs.failed != ''" and "exit 1" in report["run"]
