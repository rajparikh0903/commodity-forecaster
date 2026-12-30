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


@flow(name="daily-ingest")
def daily_ingest():
    one = ("--commodity", active()[0].name)
    run("ingestion/fetch_prices.py", *one)
    run("ingestion/fetch_usdinr.py")
    run("ingestion/fetch_fred.py")
    build("ingestion/build_dataset.py", *one)   # no retries
    build("features/build_features.py", *one)      # today's clues
    build("predictions/create_log.py")       # adds tables that do not exist yet
    build("training/train_ensemble.py", *one)      # only when missing or out of date
    build("predictions/make_forecast.py", *one)    # save today's 3 forecasts and the range
    build("predictions/fill_actuals.py", *one)     # score forecasts from 5 days ago
    build("monitoring/check_error.py", *one)
    build("monitoring/check_drift.py", *one)
    build("monitoring/retrain_if_needed.py", *one)
    build("monitoring/notify.py", *one)            # message if there was an alarm


if __name__ == "__main__":
    daily_ingest.serve(name="daily", cron="30 4 * * *")
