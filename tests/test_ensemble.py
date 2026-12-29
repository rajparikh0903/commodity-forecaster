import duckdb
import numpy as np
import pandas as pd
import pytest
import yaml

from common import FEATURES, HORIZON, TARGET, VOL_FEATURES, VOL_TARGET
from training.ensemble import make_price_model, range_width
from training.train_ensemble import walk_forward


def made_up_features():
    rng = np.random.default_rng(0)
    days = pd.bdate_range("2024-01-01", "2025-12-31")
    columns = list(dict.fromkeys(FEATURES + VOL_FEATURES + [TARGET, VOL_TARGET]))
    df = pd.DataFrame(rng.normal(0, 0.01, (len(days), len(columns))), columns=columns)
    df.insert(0, "date", days)
    df["gold_close"] = 1000.0
    return df


def test_backtest_never_sees_answers_from_the_month_it_forecasts():
    df = made_up_features()
    start = df.index[df["date"] >= "2025-12-01"][0]
    before = walk_forward(df, len(df) - start)[["pred_return", "pred_vol"]]

    # rows from here on have answers that were not known on 1 December
    future = df.copy()
    future.loc[start - HORIZON:, [TARGET, VOL_TARGET]] = 9.0
    after = walk_forward(future, len(df) - start)[["pred_return", "pred_vol"]]
    pd.testing.assert_frame_equal(before, after)

    # the row just before was known, so it must make a difference
    known = df.copy()
    known.loc[start - HORIZON - 1, [TARGET, VOL_TARGET]] = 9.0
    changed = walk_forward(known, len(df) - start)[["pred_return", "pred_vol"]]
    assert (changed != before).all().all()


def test_price_model_is_the_average_of_its_three_parts():
    df = made_up_features()
    model = make_price_model().fit(df[FEATURES], df[TARGET])
    parts, today = model.named_estimators_, df[FEATURES].tail(1)

    expected = (parts["extra_trees"].predict(today) + parts["neighbours"].predict(today)
                + df[TARGET].mean() / 2) / 3
    assert model.predict(today) == pytest.approx(expected)


def test_range_would_have_held_for_the_chosen_share_of_days():
    errors = np.random.default_rng(0).exponential(1, 1000)
    width = range_width(errors, 0.02, 0.8)
    assert (errors * 0.02 <= width).mean() == pytest.approx(0.8, abs=0.002)
    assert range_width(errors, 0.04, 0.8) == pytest.approx(2 * width)   # jumpier, so wider


def prepare(project):
    project.run("ingestion/build_dataset.py")
    project.run("features/build_features.py")
    project.run("predictions/create_log.py")


def test_range_is_scored_when_the_real_price_arrives(project):
    prepare(project)
    with duckdb.connect(project.db) as con:
        days = con.execute("SELECT date, gold_close FROM gold_daily ORDER BY date").fetchall()
        for i, source, low, high in [(-10, "live", 0, 1e6), (-9, "live", 0, 1),
                                     (-8, "backtest", None, None), (-1, "live", 0, 1e6)]:
            con.execute("""INSERT INTO forecast_range VALUES
                (?, 'ensemble', ?, 1, 1, 1, 0.8, ?, ?, NULL, NULL)""",
                        [days[i][0], source, low, high])

    project.run("predictions/fill_actuals.py")

    with duckdb.connect(project.db, read_only=True) as con:
        rows = con.execute(
            "SELECT actual_price, inside FROM forecast_range ORDER BY made_on").fetchall()
    assert [r[1] for r in rows] == [True, False, None, None]
    assert rows[0][0] == pytest.approx(days[-5][1])
    assert rows[3][0] is None      # the future is not known yet


def test_ensemble_runs_beside_lightgbm(project):
    path = project.path / "configs" / "settings.yaml"
    settings = yaml.safe_load(path.read_text(encoding="utf-8"))
    settings["ensemble"]["calibration_days"] = 40      # fewer months to train, so faster
    path.write_text(yaml.safe_dump(settings), encoding="utf-8")
    prepare(project)
    project.run("training/train_lgbm.py")
    project.run("registry/set_champion.py", "1")

    # without an ensemble the main forecast still works
    first = project.run("predictions/make_forecast.py").stdout
    assert "no ensemble yet" in first

    assert "does not exist yet" in project.run("training/train_ensemble.py").stdout
    assert "up to date" in project.run("training/train_ensemble.py").stdout
    second = project.run("predictions/make_forecast.py").stdout
    assert second.splitlines()[0] == first.splitlines()[0]    # LightGBM is not affected

    with duckdb.connect(project.db, read_only=True) as con:
        assert con.execute("SELECT COUNT(DISTINCT model) FROM prediction_log").fetchone() == (3,)
        low, middle, high = con.execute(
            "SELECT low, pred_price, high FROM forecast_range WHERE source = 'live'").fetchone()
        assert con.execute("SELECT COUNT(*) FROM forecast_range WHERE source = 'backtest'"
                           ).fetchone() == (40 + HORIZON,)
    assert low < middle < high
    assert "ensemble trial: 0 of 120" in project.run("predictions/scoreboard.py").stdout
