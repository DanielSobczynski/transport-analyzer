import gzip
import hashlib
import json

import pytest

from transport_analyzer.accessibility.pages import STATIC, stage


def test_compact_site(tmp_path):
    site = tmp_path / "site"
    for name in STATIC:
        (site / name).parent.mkdir(parents=True, exist_ok=True)
        (site / name).write_text("{}", encoding="utf-8")
    (site / "private.txt").touch()
    source = site / "data/times.bin"
    raw = b"abc" * 1000
    source.write_bytes(raw)
    item = {"file": source.name, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
    manifest = {"layers": {}, "scenarios": [{"times": item}] * 2}
    (site / "data/manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    dest = tmp_path / "pages"
    report = stage(site, dest)
    assert report["compressed_bytes"] < report["unique_input_bytes"] == len(raw)
    (packed,) = (dest / "data").glob("*.bin")
    assert gzip.decompress(packed.read_bytes()) == raw
    assert not (dest / "private.txt").exists()
    with pytest.raises(FileExistsError):
        stage(site, dest)
    source.write_bytes(b"bad")
    with pytest.raises(ValueError, match="Invalid asset"):
        stage(site, tmp_path / "bad")
    assert not (tmp_path / "bad").exists()
