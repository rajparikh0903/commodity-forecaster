"""Fetch the database from the private Hugging Face dataset.

Used when HF_TOKEN and HF_DATASET are set, as on Render. A read-only token is enough.
"""
import logging
import os
import tempfile
import threading
import time
import zipfile
from pathlib import Path

from huggingface_hub import hf_hub_download

REFRESH_SECONDS = 3600          # look for newer data at most once an hour
MEMBER = "data/duckdb/commodities.duckdb"
FOLDER = Path(tempfile.gettempdir()) / "commodity-api"

_lock = threading.Lock()
_path = None
_checked = 0.0


def configured():
    return bool(os.getenv("HF_TOKEN") and os.getenv("HF_DATASET"))


def fetch():
    """Download state.zip (only if it changed) and unpack just the database."""
    archive = hf_hub_download(os.environ["HF_DATASET"], "state.zip",
                              repo_type="dataset", token=os.environ["HF_TOKEN"])
    with zipfile.ZipFile(archive) as z:
        # a new name for new content, so a running query keeps its old file
        target = FOLDER / f"{z.getinfo(MEMBER).CRC:08x}.duckdb"
        if not target.exists():
            FOLDER.mkdir(parents=True, exist_ok=True)
            tmp = target.with_suffix(".tmp")
            tmp.write_bytes(z.read(MEMBER))
            os.replace(tmp, target)
    return str(target)


def db_path():
    """Path of the newest database we have, or None if none could be fetched."""
    global _path, _checked
    with _lock:
        if _path is None or time.monotonic() - _checked > REFRESH_SECONDS:
            try:
                _path = fetch()
                _checked = time.monotonic()
            except Exception:
                # keep serving the old copy and try again on the next request
                logging.exception("could not fetch the data from Hugging Face")
        return _path
