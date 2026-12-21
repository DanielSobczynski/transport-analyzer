import io
import shutil
from pathlib import Path
from zipfile import BadZipFile, ZipFile

import pytest

from transport_analyzer.gtfs import acquire


class Response(io.BytesIO):
    @property
    def headers(self):
        return {}


def feed(added="1"):
    data = io.BytesIO()
    with ZipFile(data, "w") as archive:
        for name in acquire.REQUIRED:
            archive.writestr(name, "placeholder")
        archive.writestr(
            "calendar_dates.txt", f"service_id,date,exception_type\nx,20261221,{added}\n"
        )
    return Response(data.getvalue())


@pytest.fixture
def root(tmp_path, monkeypatch):
    (tmp_path / "config").mkdir()
    shutil.copy(Path(__file__).parents[1] / "config/sources.toml", tmp_path / "config")
    monkeypatch.setattr(acquire, "urlopen", lambda *a, **kw: feed())
    return tmp_path


def test_preserve_snapshots(root):
    first = acquire.acquire(root)
    second = acquire.acquire(root)
    assert first != second
    acquire.verify(first)
    acquire.verify(second)


def test_integrity(root):
    snapshot = acquire.acquire(root)
    (snapshot / "GTFS_KRK_M.zip").write_bytes(b"changed")
    with pytest.raises(ValueError, match="Integrity"):
        acquire.verify(snapshot)


def test_partial_download(root, monkeypatch):
    def fetch(url, timeout):
        return feed() if url.endswith("A.zip") else Response(b"maintenance")

    monkeypatch.setattr(acquire, "urlopen", fetch)
    with pytest.raises(BadZipFile):
        acquire.acquire(root)
    assert not list((root / "data/raw/gtfs").iterdir())


def test_no_active_service(tmp_path):
    path = tmp_path / "test.zip"
    path.write_bytes(feed("2").getvalue())
    with pytest.raises(ValueError, match="no active"):
        acquire.inspect_archive(path)


def test_retry(tmp_path, monkeypatch):
    def fetch(url, timeout):
        if not calls:
            calls.append(url)
            raise TimeoutError
        return feed()

    calls = []
    monkeypatch.setattr(acquire, "urlopen", fetch)
    monkeypatch.setattr(acquire.time, "sleep", lambda delay: None)
    assert acquire.download("https://example.org", tmp_path / "file.zip")["bytes"] > 0
