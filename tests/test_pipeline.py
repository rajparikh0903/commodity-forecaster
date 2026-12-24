import shutil

import duckdb
import pandas as pd
import pytest
from conftest import make_code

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
        df = con.execute("SELECT gold_close, target_5d FROM gold_features ORDER BY date").df()

    expected = df["gold_close"].iloc[105] / df["gold_close"].iloc[100] - 1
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
        days = con.execute("SELECT date, gold_close FROM gold_daily ORDER BY date").fetchall()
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


def test_full_loop_then_move_to_another_folder(project, tmp_path_factory):
    prepare(project)
    project.run("training/train_lgbm.py")
    project.run("registry/set_champion.py", "1")
    project.run("predictions/make_forecast.py")
    project.run("monitoring/check_error.py")
    project.run("monitoring/check_drift.py")
    result = project.run("training/challenger.py")

    assert "champion is version" in result.stdout
    assert one(project.db, "SELECT COUNT(*), COUNT(DISTINCT model) FROM prediction_log") == (2, 2)

    # pack, unpack somewhere else, delete the original, and forecast again
    archive = tmp_path_factory.mktemp("archive") / "state.zip"
    project.run("scripts/state.py", "pack", str(archive))
    moved = make_code(tmp_path_factory.mktemp("moved"))
    moved.run("scripts/state.py", "unpack", str(archive))
    shutil.rmtree(project.path / "mlruns")

    assert "lgbm $" in moved.run("predictions/make_forecast.py").stdout
