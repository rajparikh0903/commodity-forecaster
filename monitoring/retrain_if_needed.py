import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # project folder

from commodities import arguments
from common import DB_PATH
import subprocess
import sys

import duckdb
import yaml

commodity = arguments("Train a new model if today's checks raised an alarm.").parse_args().commodity
with open("configs/settings.yaml") as f:
    WAIT = yaml.safe_load(f)["monitoring"]["retrain_wait_days"]

con = duckdb.connect(DB_PATH, read_only=True)


def todays_alarm(table, column):
    """Latest result of today's check."""
    row = con.execute(
        f"SELECT {column} FROM {table} WHERE checked_on = current_date "
        "ORDER BY rowid DESC LIMIT 1"
    ).fetchone()
    if row is None:
        raise SystemExit(f"No check for today in {table}. Run the monitoring scripts first.")
    return row[0]


error_alarm = todays_alarm("monitor_log", "error_alarm")
drift_alarm = todays_alarm("drift_log", "drift_alarm")
newest_day = con.execute(f"SELECT MAX(date) FROM {commodity.features_table}").fetchone()[0]
last_retrain = con.execute("SELECT MAX(data_day) FROM retrain_log").fetchone()[0]
days_since = con.execute(f"SELECT COUNT(*) FROM {commodity.features_table} WHERE date > ?",
                         [last_retrain]).fetchone()[0]     # trading days
con.close()   # release the database before the challenger opens it

if not (error_alarm or drift_alarm):
    print("no alarms, champion stays")
elif last_retrain is not None and days_since < WAIT:
    print(f"alarm, but the last retrain was {days_since} trading days ago (waiting for {WAIT})")
else:
    print(f"retraining (error alarm: {error_alarm}, drift alarm: {drift_alarm})")
    subprocess.run([sys.executable, "training/challenger.py", "--commodity", commodity.name], check=True)
    # counted from here even if the challenger lost, as in evaluation/retraining.py
    con = duckdb.connect(DB_PATH)
    con.execute("INSERT INTO retrain_log VALUES (?)", [newest_day])
    con.close()
