import shutil

import duckdb
import numpy as np
import pandas as pd
import pytest
import yaml
from conftest import make_code
from sklearn.dummy import DummyRegressor

from commodities import load
from common import DRIFT_FEATURES, FEATURES
from evaluation.retraining import History, fit_and_forecast
from evaluation.walk_forward import make_lgbm
from training.splits import train_before


def prepare(project):
    project.run("ingestion/build_dataset.py")
    project.run("features/build_features.py")
    project.run("predictions/create_log.py")


def one(db, sql, params=()):
    with duckdb.connect(db, read_only=True) as con:
        return con.execute(sql, list(params)).fetchone()


def test_bad_exchange_rate_stops_the_run(project):
    path = project.path / "data" / "raw" / "usdinr.csv"
    df = pd.read_csv(path, index_col=0)
    df.iloc[-1] = 5000
    df.to_csv(path)

    result = project.run("ingestion/build_dataset.py", check=False)

    assert result.returncode != 0
    assert "USD/INR outside" in result.stderr


def test_target_is_the_move_over_the_next_5_days(project):
    prepare(project)
    with duckdb.connect(project.db, read_only=True) as con:
        df = con.execute("SELECT close, target_5d FROM gold_features ORDER BY date").df()

    expected = df["close"].iloc[105] / df["close"].iloc[100] - 1
    assert df["target_5d"].iloc[100] == pytest.approx(expected)
    assert df["target_5d"].tail(5).isna().all()   # the future is not known yet


def test_training_rows_end_before_the_test_period_is_visible():
    days = pd.bdate_range("2023-12-01", "2024-01-31")
    df = pd.DataFrame({"date": days})
    df["target_date"] = df["date"].shift(-5)

    train = train_before(df, "2024-01-01")

    assert train["target_date"].max() == pd.Timestamp("2023-12-29")   # last trading day of 2023


def test_old_forecast_is_scored_with_the_price_5_days_later(project):
    prepare(project)
    with duckdb.connect(project.db) as con:
        days = con.execute("SELECT date, close FROM gold_daily ORDER BY date").fetchall()
        made_on, price = days[-10]
        con.execute("INSERT INTO prediction_log VALUES (?, 'naive', 5, ?, ?, NULL, NULL)",
                    [made_on, price, price])

    project.run("predictions/fill_actuals.py")

    actual, error = one(project.db, "SELECT actual_price, abs_error FROM prediction_log")
    assert actual == pytest.approx(days[-5][1])
    assert error == pytest.approx(abs(days[-5][1] - price))


@pytest.mark.parametrize("error, alarm", [(1, False), (100, True)])
def test_error_alarm_follows_the_threshold(project, error, alarm):
    project.run("predictions/create_log.py")
    with duckdb.connect(project.db) as con:
        for model, size in [("lgbm", error), ("naive", error + 1)]:
            con.execute("INSERT INTO prediction_log VALUES "
                        "(current_date, ?, 5, 1000, 1000, 1000, ?)", [model, size])

    project.run("monitoring/check_error.py")

    assert one(project.db, "SELECT error_alarm FROM monitor_log") == (alarm,)

    with duckdb.connect(project.db) as con:
        con.execute("CREATE TABLE drift_log (checked_on DATE, drift_share DOUBLE, drift_alarm BOOLEAN)")
    message = project.run("monitoring/notify.py").stdout
    assert ("Error alarm" in message) == alarm


@pytest.mark.parametrize("shifted, share, alarm", [
    (["real_yield", "vol_20d", "ma_gap"], 0, False),   # slow inputs are not checked
    (DRIFT_FEATURES, 1, True),
])
def test_drift_check_ignores_the_slow_inputs(project, shifted, share, alarm):
    prepare(project)
    with duckdb.connect(project.db) as con:
        df = con.execute("SELECT * FROM gold_features ORDER BY date").df()
        for name in FEATURES:                          # the same pattern all year: no drift
            df[name] = np.arange(len(df)) % 10.0
        df.loc[df.index[-30:], shifted] += 100         # then a big jump in the last 30 days
        con.execute("CREATE OR REPLACE TABLE gold_features AS SELECT * FROM df")

    project.run("monitoring/check_drift.py")

    assert one(project.db, "SELECT drift_share, drift_alarm FROM drift_log") == (share, alarm)
    # which inputs drifted is saved too, and a second check on the same day replaces the first
    project.run("monitoring/check_drift.py")
    with duckdb.connect(project.db, read_only=True) as con:
        details = con.execute("SELECT commodity, input, drifted FROM drift_detail").fetchall()
    assert sorted(details) == sorted(("gold", name, name in shifted) for name in DRIFT_FEATURES)


def test_retrain_waits_20_trading_days_after_the_last_one(project):
    prepare(project)
    challenger = project.path / "training" / "challenger.py"
    challenger.write_text("print('challenger ran')")       # the real one is tested below
    with duckdb.connect(project.db) as con:
        days = [d for d, in con.execute("SELECT date FROM gold_features ORDER BY date").fetchall()]
        con.execute("CREATE TABLE monitor_log (checked_on DATE, lgbm_mape DOUBLE, "
                    "naive_mape DOUBLE, error_alarm BOOLEAN)")
        con.execute("CREATE TABLE drift_log (checked_on DATE, drift_share DOUBLE, drift_alarm BOOLEAN)")
        con.execute("INSERT INTO drift_log VALUES (current_date, 0, false)")

    def retrains(alarm, last_retrain=None):
        with duckdb.connect(project.db) as con:
            con.execute("INSERT INTO monitor_log VALUES (current_date, 1, 1, ?)", [alarm])
            con.execute("DELETE FROM retrain_log")
            if last_retrain:
                con.execute("INSERT INTO retrain_log VALUES (?)", [last_retrain])
        return "challenger ran" in project.run("monitoring/retrain_if_needed.py").stdout

    assert not retrains(alarm=False)
    assert retrains(alarm=True)                            # never retrained before
    assert one(project.db, "SELECT MAX(data_day) FROM retrain_log") == (days[-1].date(),)
    assert not retrains(alarm=True, last_retrain=days[-20])     # 19 trading days ago
    assert retrains(alarm=True, last_retrain=days[-21])         # 20 trading days ago

    challenger.write_text("raise SystemExit(1)")           # a failed run is tried again tomorrow
    with duckdb.connect(project.db) as con:
        con.execute("DELETE FROM retrain_log")
    assert project.run("monitoring/retrain_if_needed.py", check=False).returncode != 0
    assert one(project.db, "SELECT COUNT(*) FROM retrain_log") == (0,)


def check_saved_results(project):
    """challenger.py saves its result, and the copy job finds the same one in MLflow."""
    rows = "SELECT * FROM retrain_result ORDER BY run_id"
    with duckdb.connect(project.db) as con:
        saved = con.execute(rows).fetchall()
        newest = con.execute("SELECT MAX(date) FROM gold_features").fetchone()[0].date()
        run_id, commodity, day, outcome, version, new, old, naive = saved[0]
        # the first champion has no train_end tag, so it cannot be tested fairly
        assert (len(saved), commodity, day, outcome, version, old) == (1, "gold", newest, "reset", 2, None)
        assert new > 0 and naive > 0
        con.execute("DELETE FROM retrain_result")

    for _ in range(2):          # a second run adds nothing twice
        project.run("scripts/copy_old_results.py")
        assert one(project.db, "SELECT COUNT(*) FROM retrain_result") == (1,)
    copied = one(project.db, rows)
    assert copied[:5] == saved[0][:5]
    assert copied[5:] == pytest.approx(saved[0][5:])
    # both tables now hold the drift result and the retrain, without touching the others
    assert one(project.db, "SELECT COUNT(*) FROM drift_detail") == (len(DRIFT_FEATURES),)


def test_full_loop_then_move_to_another_folder(project, tmp_path_factory):
    prepare(project)
    project.run("training/train_lgbm.py")
    project.run("registry/set_champion.py", "1")
    project.run("predictions/make_forecast.py")
    project.run("monitoring/check_error.py")
    project.run("monitoring/check_drift.py")
    result = project.run("training/challenger.py")

    assert "champion is version 2" in result.stdout
    check_saved_results(project)
    # the retraining experiment judges a new model the same way
    with duckdb.connect(project.db, read_only=True) as con:
        df = con.execute("SELECT * FROM gold_features ORDER BY date").df()
    settings = yaml.safe_load((project.path / "configs" / "settings.yaml").read_text())
    past = History(df, 2025, settings, load("gold").retrain_threshold, DummyRegressor)
    today = len(df) - 1
    end = past.train_end(today, contest=True)
    past.forecasts[end] = fit_and_forecast(df, make_lgbm, end)
    new, naive = past.contest_errors(today, end)
    assert f"'chall_mae': {new:.2f}".rstrip("0") in result.stdout
    assert f"'naive_mae': {naive:.2f}".rstrip("0") in result.stdout
    assert one(project.db, "SELECT COUNT(*), COUNT(DISTINCT model) FROM prediction_log") == (2, 2)

    # pack, unpack somewhere else, delete the original, and forecast again
    archive = tmp_path_factory.mktemp("archive") / "state.zip"
    project.run("scripts/state.py", "pack", str(archive))
    moved = make_code(tmp_path_factory.mktemp("moved"))
    moved.run("scripts/state.py", "unpack", str(archive))
    shutil.rmtree(project.path / "mlruns")

    assert "lgbm $" in moved.run("predictions/make_forecast.py").stdout
