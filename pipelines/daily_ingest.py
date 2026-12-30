"""The daily run: shared inputs once, then every active commodity on its own.

When one commodity fails, the others still finish and are saved. Its name goes to GitHub Actions,
where the last step of the workflow then fails, so that you get an email.
"""
import os
import subprocess
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # project folder

from prefect import flow, task

from commodities import active


@task(retries=2, retry_delay_seconds=60)
def run(script, *args):
    subprocess.run([sys.executable, script, *args], check=True)


@task(retries=0)
def build(script, *args):
    subprocess.run([sys.executable, script, *args], check=True)


def one_commodity(name):
    one = ("--commodity", name)
    run("ingestion/fetch_prices.py", *one)
    build("ingestion/build_dataset.py", *one)            # no retries
    build("features/build_features.py", *one)            # today's clues
    build("training/challenger.py", *one, "--if-missing")    # the first model, only when there is none
    build("training/train_ensemble.py", *one)            # only when missing or out of date
    build("predictions/make_forecast.py", *one)          # today's 3 forecasts and the range, and missed days
    build("predictions/fill_actuals.py", *one)           # score forecasts from 5 days ago
    build("monitoring/check_error.py", *one)
    build("monitoring/check_drift.py", *one)
    build("monitoring/retrain_if_needed.py", *one)
    build("monitoring/notify.py", *one)                  # an alarm that started or ended
    build("training/delete_old_models.py", *one)


def report(failed):
    """Tell the workflow which commodities failed."""
    if failed and os.getenv("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
            f.write(f"failed={', '.join(failed)}\n")


@flow(name="daily-ingest")
def daily_ingest():
    # every commodity needs these, so a failure here stops everything
    run("ingestion/fetch_usdinr.py")
    run("ingestion/fetch_fred.py")
    build("predictions/create_log.py")                   # log tables, and the list of commodities
    names, failed = [c.name for c in active()], []
    for name in names:
        try:
            one_commodity(name)
        except Exception as problem:
            print(f"{name} FAILED, going on with the next one: {problem}")
            failed.append(name)
    if len(failed) == len(names):
        raise RuntimeError(f"every commodity failed: {', '.join(failed)}")
    report(failed)
    return failed


if __name__ == "__main__":
    daily_ingest.serve(name="daily", cron="30 4 * * *")
