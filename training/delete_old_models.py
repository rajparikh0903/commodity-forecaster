"""Keep the newest 3 versions of each ensemble and volatility model, and delete the others.

    python training/delete_old_models.py --commodity gold

A new pair is trained every 30 days and takes about 23 MB. MLflow leaves the files behind when a
version is deleted, so this removes them too. The version in use is always kept, and the
LightGBM versions are not touched.
"""
import shutil
import sys
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import url2pathname
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # project folder

import mlflow
from mlflow import MlflowClient

from commodities import arguments
from common import TRACKING_URI
from training.ensemble import champion_version

KEEP = 3


def model_folder(client, version):
    """The folder with this version's files, but only when it is surely one model's own folder."""
    where = client.get_model_version_download_uri(version.name, version.version)
    artifacts = Path(url2pathname(urlsplit(where).path) if where.startswith("file:") else where)
    folder, ours = artifacts.parent, Path("mlruns").resolve()
    if artifacts.name == "artifacts" and folder.name.startswith("m-") and ours in folder.resolve().parents:
        return folder
    raise RuntimeError(f"{version.name} version {version.version} is not stored where expected: {where}")


def main():
    commodity = arguments(__doc__).parse_args().commodity
    mlflow.set_tracking_uri(TRACKING_URI)
    client, deleted = MlflowClient(), []
    for name in (commodity.ensemble_name, commodity.volatility_name):
        in_use = champion_version(name)
        if in_use is None:
            continue
        versions = sorted(client.search_model_versions(f"name = '{name}'"), key=lambda v: int(v.version), reverse=True)
        for version in versions[KEEP:]:
            if version.version == in_use.version:
                continue
            folder = model_folder(client, version)
            client.delete_model_version(name, version.version)
            client.delete_logged_model(folder.name)
            shutil.rmtree(folder)
            deleted.append(f"{name} version {version.version}")
    print("deleted " + ", ".join(deleted) if deleted else "no old models to delete")


if __name__ == "__main__":
    main()
