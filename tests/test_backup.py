import re
import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import sync  # noqa: E402


@pytest.fixture
def storage(tmp_path, monkeypatch):
    """Pretend to be Hugging Face: remember what was uploaded, and under which name."""
    saved = {}

    class Api:
        def __init__(self, token):
            pass

        def upload_file(self, path_or_fileobj, path_in_repo, repo_id, repo_type):
            assert (repo_id, repo_type) == ("test/test", "dataset")
            saved[path_in_repo] = Path(path_or_fileobj).read_bytes()

    monkeypatch.setenv("HF_TOKEN", "test")
    monkeypatch.setenv("HF_DATASET", "test/test")
    monkeypatch.setattr(sync, "HfApi", Api)
    monkeypatch.chdir(tmp_path)
    return saved


def test_backup_is_a_dated_copy_of_what_was_downloaded(storage, tmp_path):
    with zipfile.ZipFile(tmp_path / sync.ARCHIVE, "w") as z:
        z.writestr("note.txt", "TEST DATA")

    sync.backup()

    (name, content), = storage.items()
    assert re.fullmatch(r"backups/state-\d{4}-\d\d-\d\d-\d{6}\.zip", name)     # never state.zip itself
    assert content == (tmp_path / sync.ARCHIVE).read_bytes()


def test_no_backup_without_a_download(storage):
    with pytest.raises(FileNotFoundError):
        sync.backup()
    assert storage == {}
