import zipfile
from datetime import date

import duckdb
import pytest
from fastapi.testclient import TestClient

from api import cloud
from api.main import app

client = TestClient(app)


def make_archive(folder, price):
    db = folder / f"{price}.duckdb"
    with duckdb.connect(str(db)) as con:
        con.execute("CREATE TABLE prediction_log (made_on DATE, model VARCHAR, "
                    "base_price DOUBLE, pred_price DOUBLE)")
        con.execute("INSERT INTO prediction_log VALUES (?, 'lgbm', ?, ?)",
                    [date.today(), price, price])
    archive = folder / f"{price}.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.write(db, cloud.MEMBER)
    return str(archive)


@pytest.fixture
def storage(tmp_path, monkeypatch):
    """Pretend to be Hugging Face. Set storage["file"] to what it should return."""
    state = {"file": None}

    def download(*args, **kwargs):
        if state["file"] is None:
            raise OSError("storage is down")
        return state["file"]

    monkeypatch.setenv("HF_TOKEN", "test")
    monkeypatch.setenv("HF_DATASET", "test/test")
    monkeypatch.setattr(cloud, "hf_hub_download", download)
    monkeypatch.setattr(cloud, "FOLDER", tmp_path / "cache")
    monkeypatch.setattr(cloud, "_path", None)
    return state


def price():
    return client.get("/forecast").json()["base_price"]


def test_serves_the_data_from_storage_and_picks_up_changes(storage, tmp_path, monkeypatch):
    storage["file"] = make_archive(tmp_path, 100)
    assert price() == 100

    storage["file"] = make_archive(tmp_path, 200)
    assert price() == 100                          # checked less than an hour ago

    monkeypatch.setattr(cloud, "REFRESH_SECONDS", -1)
    assert price() == 200

    storage["file"] = None                         # outage: keep the last copy
    assert price() == 200


def test_503_when_storage_never_answered(storage):
    assert client.get("/forecast").status_code == 503
