"""Try the change of the database on a copy of the live data, before the daily run does it for real.

    python scripts/try_migration.py state.zip

Download state.zip from the Hugging Face dataset page first, and keep it. This works in a temporary
folder and changes neither the file nor your own database. Do not merge if it reports a problem.
"""
import sys
import tempfile
import zipfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # project folder

import duckdb

from commodities import active
from common import DB_PATH
from predictions.create_log import NEW, OLD, columns, count, in_one_step, prepare, undo

EXTRA_DAY = "2099-01-01"        # an invented forecast, made after the change and kept by the undo


def contents(con, tables):
    """{table: (columns, rows)} in the order they were written."""
    return {t: (columns(con, t), con.execute(f"SELECT * FROM {t} ORDER BY rowid").fetchall()) for t in tables if columns(con, t)}


def others(con):
    """Row counts of the tables that must not change at all."""
    names = [n for n, in con.execute("SELECT table_name FROM duckdb_tables() ORDER BY 1").fetchall()]
    return {n: count(con, n) for n in names if n not in NEW and n != "commodities"}


def try_it(con):
    """The problems found, as sentences. Prints what it does."""
    old, rest = contents(con, OLD), others(con)
    if any("commodity" in names for names, _ in old.values()):
        return ["this database is in the new format already, so there is nothing to try"]
    if "prediction_log" not in old:
        return ["there is no prediction_log in this database"]
    problems = []

    prepare(con, active())
    new = contents(con, NEW)
    for table, (names, rows) in old.items():
        print(f"  {table}: {len(rows)} rows before, {len(new[table][1])} after")
        positions = [new[table][0].index(name) for name in names]
        if [tuple(row[i] for i in positions) for row in new[table][1]] != rows:
            problems.append(f"{table} does not hold the same rows after the change")
    sources = con.execute("SELECT source, COUNT(*) FROM prediction_log GROUP BY source ORDER BY source").fetchall()
    print("  forecasts:", ", ".join(f"{n} {source}" for source, n in sources))

    prepare(con, active())
    if contents(con, NEW) != new:
        problems.append("a second run changed something")
    if any(others(con).get(table) != n for table, n in rest.items()):
        problems.append("another table changed its row count")

    extra = [EXTRA_DAY, "naive", 5, 1.0, 1.0, None, None]
    con.execute("INSERT INTO prediction_log (commodity, made_on, model, horizon, base_price, pred_price, source) "
                "SELECT name, ?, ?, ?, ?, ?, 'live' FROM commodities WHERE position = 0", extra[:5])
    in_one_step(con, undo)
    back = contents(con, OLD)
    kept = back["prediction_log"][1].pop()
    if [str(kept[0]), *kept[1:]] != extra:
        problems.append("the undo lost a forecast made after the change")
    problems += [f"{table} is not the same again after the undo" for table in old if back[table] != old[table]]
    print("  changed back, with a new forecast kept")
    return problems


def main():
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    with tempfile.TemporaryDirectory() as folder:
        with zipfile.ZipFile(sys.argv[1]) as archive:
            archive.extract(DB_PATH, folder)
        con = duckdb.connect(str(Path(folder) / DB_PATH))
        problems = try_it(con)
        con.close()
    if problems:
        raise SystemExit("DO NOT MERGE: " + "; ".join(problems))
    print("All rows matched, a second run changed nothing, and the undo works.")


if __name__ == "__main__":
    main()
