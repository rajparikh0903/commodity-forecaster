import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # project folder

from common import DB_PATH
import subprocess
import sys

import duckdb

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
con.close()   # release the database before the challenger opens it

if error_alarm or drift_alarm:
    print(f"retraining (error alarm: {error_alarm}, drift alarm: {drift_alarm})")
    subprocess.run([sys.executable, "training/challenger.py"], check=True)
else:
    print("no alarms, champion stays")