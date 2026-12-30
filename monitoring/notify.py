"""Send a message when today's checks raised an alarm.

In GitHub Actions this opens an issue, and GitHub emails you about it.
Anywhere else it only prints the message.
"""
import json
import os
import sys
import urllib.request
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # project folder

import duckdb

from commodities import arguments
from common import DB_PATH

LABEL = "alarm"


def latest_today(con, table, columns, commodity):
    return con.execute(
        f"SELECT {columns} FROM {table} WHERE commodity = ? AND checked_on = current_date "
        "ORDER BY rowid DESC LIMIT 1", [commodity.name]).fetchone()


def build_message(commodity):
    """Return the text to send, or None when there is nothing to report."""
    con = duckdb.connect(DB_PATH, read_only=True)
    error = latest_today(con, "monitor_log", "error_alarm, lgbm_mape, naive_mape", commodity)
    drift = latest_today(con, "drift_log", "drift_alarm, drift_share", commodity)
    con.close()
    lines = []
    if error and error[0]:
        lines.append(f"Error alarm: LightGBM {error[1]:.2f}%, naive {error[2]:.2f}%.")
    if drift and drift[0]:
        lines.append(f"Drift alarm: {drift[1]:.0%} of features drifted.")
    return "\n".join(lines) or None


def github(path, data=None):
    repo = os.environ["GITHUB_REPOSITORY"]
    request = urllib.request.Request(
        f"https://api.github.com/repos/{repo}/{path}",
        data=None if data is None else json.dumps(data).encode(),
        headers={"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}",
                 "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def send(title, message, label):
    """Print the message and, in GitHub Actions, open an issue unless one with this label is open."""
    print(message)
    if os.getenv("GITHUB_ACTIONS") != "true" or not os.getenv("GITHUB_TOKEN"):
        return
    # one open issue is enough; do not open a new one every day
    if github(f"issues?labels={label}&state=open"):
        print(f"an issue with the label {label} is already open")
        return
    github("issues", {"title": title, "body": message, "labels": [label]})
    print("opened a GitHub issue")


def main():
    message = build_message(arguments("Report today's alarms.").parse_args().commodity)
    if message is None:
        print("no alarms, nothing to send")
        return
    send("Model alarm", message, LABEL)


if __name__ == "__main__":
    main()
