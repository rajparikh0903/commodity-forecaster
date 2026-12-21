"""Move the data and models to another machine.

    python scripts/state.py pack state.zip      # on the old machine
    python scripts/state.py unpack state.zip    # on the new one, in the project folder

mlflow.db stores full folder paths, so unpack rewrites them for the new folder.
"""
import re
import sqlite3
import sys
import zipfile
from pathlib import Path

ITEMS = ["data/raw", "data/duckdb", "mlflow.db", "mlruns"]

# the places where MLflow stores a full path
PATH_COLUMNS = [("experiments", "artifact_location"), ("runs", "artifact_uri"),
                ("logged_models", "artifact_location"),
                ("model_versions", "storage_location")]


def pack(archive):
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
        for item in map(Path, ITEMS):
            files = [item] if item.is_file() else sorted(item.rglob("*"))
            for f in files:
                if f.is_file() and f.suffix not in {".bak", ".tmp"}:
                    z.write(f, f.as_posix())
    print(f"packed into {archive}")


def relocate(db="mlflow.db"):
    """Point every stored path at the mlruns folder next to mlflow.db."""
    new = (Path(db).resolve().parent / "mlruns").as_uri()
    con = sqlite3.connect(db)
    for table, column in PATH_COLUMNS:
        rows = con.execute(f"SELECT rowid, {column} FROM {table}").fetchall()
        for rowid, old in rows:
            match = re.search(r"/mlruns(/.*)?$", old or "")
            if match:
                con.execute(f"UPDATE {table} SET {column} = ? WHERE rowid = ?",
                            [new + (match.group(1) or ""), rowid])
    con.commit()
    con.close()


def unpack(archive):
    if Path("mlflow.db").exists():
        raise SystemExit("mlflow.db already exists here. Unpacking would overwrite your data.")
    with zipfile.ZipFile(archive) as z:
        z.extractall()
    relocate()
    print(f"unpacked {archive}")


if __name__ == "__main__":
    commands = {"pack": pack, "unpack": unpack}
    if len(sys.argv) != 3 or sys.argv[1] not in commands:
        raise SystemExit(__doc__)
    commands[sys.argv[1]](sys.argv[2])
