"""One-time job: copy the retraining results saved in MLflow into the database.

New results are written by training/challenger.py. This fills in the earlier ones, so the
API can answer questions about them. Running it twice adds nothing twice.

    python scripts/copy_old_results.py

It stops with an error, before anything is uploaded, if another table changed.
In the cloud it is started by hand: Actions > copy old results > Run workflow.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # project folder

import duckdb
import mlflow
from mlflow import MlflowClient

from commodities import active
from common import DB_PATH, HORIZON, TRACKING_URI

TABLE = "retrain_result"


def row_counts(con):
    names = [n for n, in con.execute("SELECT table_name FROM duckdb_tables() ORDER BY 1").fetchall()]
    return {n: con.execute(f'SELECT COUNT(*) FROM "{n}"').fetchone()[0] for n in names if n != TABLE}


def newest_day(days, train_end, window):
    """The newest day in the data when this challenger was trained.

    challenger.py leaves out the last HORIZON days (no answer yet), then the comparison
    days, then a gap of HORIZON days. The day before that is train_end.
    """
    position = days.index(train_end) + window + 2 * HORIZON
    return days[position] if position < len(days) else None


def old_results(client, commodity, days):
    experiment = client.get_experiment_by_name(commodity.model_name)
    if experiment is None:
        return []
    versions = {v.run_id: int(v.version) for v in client.search_model_versions(f"name = '{commodity.model_name}'")}
    runs = client.search_runs([experiment.experiment_id], "attributes.run_name = 'challenger'",
                              order_by=["attributes.start_time ASC"], max_results=5000)
    rows = []
    for run in runs:
        params, metrics, outcome = run.data.params, run.data.metrics, run.data.tags.get("outcome")
        if run.info.status != "FINISHED" or outcome is None or params.get("train_end") not in days:
            print(f"skipped {run.info.run_id}: not finished, or trained on days that are gone")
            continue
        in_use = params["champion_version"] if outcome == "rejected" else versions.get(run.info.run_id)
        rows.append([run.info.run_id, commodity.name, newest_day(days, params["train_end"], int(params["window"])),
                     outcome, in_use, metrics["chall_mae"], metrics.get("champ_mae"), metrics["naive_mae"]])
    return rows


def main():
    mlflow.set_tracking_uri(TRACKING_URI)
    con = duckdb.connect(DB_PATH)
    if not con.execute("SELECT 1 FROM duckdb_tables() WHERE table_name = ?", [TABLE]).fetchone():
        raise SystemExit(f"{TABLE} does not exist yet. Run predictions/create_log.py first.")
    before, rows = row_counts(con), []
    for commodity in active():
        days = [str(d.date()) for d, in con.execute(f"SELECT date FROM {commodity.features_table} ORDER BY date").fetchall()]
        rows += old_results(MlflowClient(), commodity, days)
    con.execute("BEGIN")
    for row in rows:
        con.execute(f"""INSERT INTO {TABLE} (run_id, commodity, data_day, outcome, champion_version, new_error_usd,
                        old_error_usd, naive_error_usd) VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING""", row)
    if row_counts(con) != before:
        con.execute("ROLLBACK")
        raise SystemExit("another table changed its row count, nothing was saved")
    con.execute("COMMIT")
    total = con.execute(f"SELECT COUNT(*) FROM {TABLE}").fetchone()[0]
    con.close()
    print(f"{len(rows)} results found in MLflow, {total} now in {TABLE}")


if __name__ == "__main__":
    main()
