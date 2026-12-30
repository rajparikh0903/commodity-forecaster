import subprocess
import sys
from prefect import flow, task

@task(retries=2, retry_delay_seconds=60)
def run(script):
    subprocess.run([sys.executable, script], check=True)

@task(retries=0)
def build(script):
    subprocess.run([sys.executable, script], check=True)

@flow(name="daily-gold-ingest")
def daily_ingest():
    run("ingestion/fetch_prices.py")
    run("ingestion/fetch_usdinr.py")
    run("ingestion/fetch_fred.py")
    build("ingestion/build_dataset.py")   # no retries
    build("features/build_features.py")      # today's clues
    build("predictions/create_log.py")       # adds tables that do not exist yet
    build("training/train_ensemble.py")      # only when missing or out of date
    build("predictions/make_forecast.py")    # save today's 3 forecasts and the range
    build("predictions/fill_actuals.py")     # score forecasts from 5 days ago
    build("monitoring/check_error.py")
    build("monitoring/check_drift.py")
    build("monitoring/retrain_if_needed.py")
    build("monitoring/notify.py")            # message if there was an alarm
if __name__ == "__main__":
    daily_ingest.serve(name="daily", cron="30 4 * * *")