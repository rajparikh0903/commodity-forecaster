"""Keep the data and models in a private Hugging Face dataset between cloud runs.

    python scripts/sync.py download     # before the daily run
    python scripts/sync.py upload       # after it succeeds
    python scripts/sync.py backup       # save a dated copy beside the original

Needs HF_TOKEN and HF_DATASET (for example "name/commodity-data").
"""
import os
import sys
from datetime import datetime, timezone

from huggingface_hub import HfApi, hf_hub_download

from state import pack, unpack   # scripts/state.py

ARCHIVE = "state.zip"


def settings():
    token, repo = os.getenv("HF_TOKEN"), os.getenv("HF_DATASET")
    if not token or not repo:
        raise SystemExit("HF_TOKEN and HF_DATASET must both be set")
    return token, repo


def download():
    token, repo = settings()
    hf_hub_download(repo, ARCHIVE, repo_type="dataset", token=token, local_dir=".")
    unpack(ARCHIVE)


def upload():
    token, repo = settings()
    pack(ARCHIVE)
    HfApi(token=token).upload_file(path_or_fileobj=ARCHIVE, path_in_repo=ARCHIVE,
                                   repo_id=repo, repo_type="dataset")
    print(f"saved to {repo}")


def backup():
    """Copy state.zip as it was downloaded, before anything changes it."""
    token, repo = settings()
    name = f"backups/state-{datetime.now(timezone.utc):%Y-%m-%d-%H%M%S}.zip"
    HfApi(token=token).upload_file(path_or_fileobj=ARCHIVE, path_in_repo=name,
                                   repo_id=repo, repo_type="dataset")
    print(f"backup saved as {name} in {repo}")


if __name__ == "__main__":
    commands = {"download": download, "upload": upload, "backup": backup}
    if len(sys.argv) != 2 or sys.argv[1] not in commands:
        raise SystemExit(__doc__)
    commands[sys.argv[1]]()
