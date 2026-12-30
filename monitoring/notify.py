"""Keep one GitHub issue open for each commodity while its alarm is on.

    python monitoring/notify.py --commodity gold

An alarm that starts opens an issue, and GitHub emails you about it. While it stays on nothing is
sent. When it ends, a comment says so and the issue is closed. Outside GitHub Actions this only
prints the message.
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
OUTCOMES = {"promoted": "A new model was trained and took over.", "reset": "A new model was trained and took over.",
            "first": "The first model was trained.", "rejected": "A new model was trained, but it was not better, so the old one stays."}


def latest_today(con, table, columns, commodity):
    return con.execute(
        f"SELECT {columns} FROM {table} WHERE commodity = ? AND checked_on = current_date "
        "ORDER BY rowid DESC LIMIT 1", [commodity.name]).fetchone()


def retrained_today(con, commodity):
    """How a retrain on the newest data ended, or None."""
    row = con.execute(f"""SELECT outcome FROM retrain_result
                          WHERE commodity = ? AND data_day = (SELECT MAX(date) FROM {commodity.features_table})
                          ORDER BY rowid DESC LIMIT 1""", [commodity.name]).fetchone()
    return row and row[0]


def build_message(con, commodity):
    """The text to send, '' when no alarm is on, or None when nothing was checked today."""
    error = latest_today(con, "monitor_log", "error_alarm, lgbm_mape, naive_mape", commodity)
    drift = latest_today(con, "drift_log", "drift_alarm, drift_share", commodity)
    if error is None and drift is None:
        return None
    lines = []
    if error and error[0]:
        lines.append(f"Error alarm: LightGBM {error[1]:.2f}%, naive {error[2]:.2f}%.")
    if drift and drift[0]:
        lines.append(f"Drift alarm: {drift[1]:.0%} of features drifted.")
    outcome = retrained_today(con, commodity) if lines else None
    if outcome:
        lines.append(OUTCOMES[outcome])
    return "\n".join(lines)


def github(path, data=None, method=None):
    repo = os.environ["GITHUB_REPOSITORY"]
    request = urllib.request.Request(
        f"https://api.github.com/repos/{repo}/{path}", method=method,
        data=None if data is None else json.dumps(data).encode(),
        headers={"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}",
                 "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def can_send():
    return os.getenv("GITHUB_ACTIONS") == "true" and bool(os.getenv("GITHUB_TOKEN"))


def open_issue(title, label):
    """Number of the open issue with this title, or None. The title keeps two commodities apart."""
    found = github(f"issues?labels={label}&state=open&per_page=100")
    return next((issue["number"] for issue in found if issue["title"] == title), None)


def send(title, message, label):
    """Print the message and, in GitHub Actions, open an issue unless this one is open already."""
    print(message)
    if not can_send():
        return
    if open_issue(title, label):
        print(f"the issue '{title}' is already open")
        return
    github("issues", {"title": title, "body": message, "labels": [label]})
    print("opened a GitHub issue")


def end(title, label):
    """Close the issue, if there is one, and say that the alarm ended."""
    print("no alarm")
    number = open_issue(title, label) if can_send() else None
    if number:
        github(f"issues/{number}/comments", {"body": "Today's checks are fine again, so this alarm has ended."})
        github(f"issues/{number}", {"state": "closed"}, method="PATCH")
        print(f"closed the issue '{title}'")


def main():
    commodity = arguments(__doc__).parse_args().commodity
    con = duckdb.connect(DB_PATH, read_only=True)
    message = build_message(con, commodity)
    con.close()
    title = f"Model alarm: {commodity.display_name}"
    if message:
        send(title, message, LABEL)
    elif message is None:
        print("nothing was checked today")
    else:
        end(title, LABEL)


if __name__ == "__main__":
    main()
