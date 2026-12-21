"""Archive complete Kraków GTFS Schedule snapshots without extracting ZIP files."""

import argparse
import csv
import hashlib
import io
import json
import time
import tomllib
from datetime import UTC, datetime
from http.client import HTTPException
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen
from uuid import uuid4
from zipfile import BadZipFile, ZipFile

REQUIRED = {"agency.txt", "routes.txt", "stops.txt", "trips.txt", "stop_times.txt"}
DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


def inspect_archive(path: Path) -> dict:
    with ZipFile(path) as archive:
        names = archive.namelist()
        if len(set(names)) != len(names) or not REQUIRED.issubset(names):
            raise ValueError(f"{path.name}: missing core tables or duplicate members")
        if not {"calendar.txt", "calendar_dates.txt"}.intersection(names):
            raise ValueError(f"{path.name}: missing calendar")
        if sum(item.file_size for item in archive.infolist()) > 2_000_000_000:
            raise ValueError("Uncompressed feed exceeds the pilot limit")
        if archive.testzip() is not None:
            raise BadZipFile(path.name)

        def rows(name: str) -> list[dict]:
            if name not in names:
                return []
            with io.TextIOWrapper(archive.open(name), encoding="utf-8-sig", newline="") as f:
                return list(csv.DictReader(f))

        calendar = rows("calendar.txt")
        dates = rows("calendar_dates.txt")
        weekly = sum(any(row[day] == "1" for day in DAYS) for row in calendar)
        added = sum(row["exception_type"] == "1" for row in dates)
        if not weekly and not added:
            raise ValueError(f"{path.name}: no active weekly service or added dates")
        return {
            "members": sorted(names),
            "feed_version": (rows("feed_info.txt") or [{}])[0].get("feed_version"),
            "weekly_services": weekly,
            "added_service_dates": added,
            "removed_service_dates": sum(row["exception_type"] == "2" for row in dates),
        }


def download(url: str, target: Path) -> dict:
    for attempt in range(3):
        try:
            digest = hashlib.sha256()
            with urlopen(url, timeout=90) as response, target.open("wb") as out:
                while chunk := response.read(1024 * 1024):
                    if out.tell() + len(chunk) > 250_000_000:
                        raise ValueError("Compressed feed exceeds the pilot limit")
                    out.write(chunk)
                    digest.update(chunk)
                expected = response.headers.get("Content-Length")
                if expected and out.tell() != int(expected):
                    raise OSError("Truncated download")
                return {
                    "sha256": digest.hexdigest(),
                    "bytes": out.tell(),
                    "retrieved_utc": datetime.now(UTC).isoformat(),
                    "last_modified": response.headers.get("Last-Modified"),
                    "etag": response.headers.get("ETag"),
                }
        except (OSError, HTTPException):
            if attempt == 2:
                raise
            time.sleep(2**attempt)
    raise RuntimeError("Download failed")


def acquire(root: Path) -> Path:
    config = tomllib.loads((root / "config/sources.toml").read_text(encoding="utf-8-sig"))[
        "ztp"
    ]
    feeds = config.pop("feeds")
    if feeds != {k: f"GTFS_KRK_{k}.zip" for k in "AMT"}:
        raise ValueError("Expected the Kraków A, M and T feeds")
    base = root / "data/raw/gtfs"
    base.mkdir(parents=True, exist_ok=True)
    name = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid4().hex[:8]
    manifest = {"snapshot_id": name, "source": config, "feeds": {}}
    with TemporaryDirectory(dir=base, prefix=".pending-") as tmp:
        stage = Path(tmp) / name
        stage.mkdir()
        for key, filename in feeds.items():
            url = config["source"].rstrip("/") + "/" + filename
            print(f"Downloading {url}", flush=True)
            file = stage / filename
            record = download(url, file)
            record.update(inspect_archive(file))
            record.update(filename=filename, url=url)
            manifest["feeds"][key] = record
            print(
                f"{key}: {record['bytes']} bytes, weekly={record['weekly_services']}, "
                f"added={record['added_service_dates']}, version={record['feed_version']}"
            )
        (stage / "manifest.json").write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        return stage.rename(base / name)


def verify(folder: Path) -> None:
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    if set(manifest["feeds"]) != set("AMT"):
        raise ValueError("Incomplete manifest")
    for key, record in manifest["feeds"].items():
        file = folder / f"GTFS_KRK_{key}.zip"
        with file.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        if digest != record["sha256"] or file.stat().st_size != record["bytes"]:
            raise ValueError(f"Integrity mismatch: {file.name}")
    print("Verified 3/3 archives")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", type=Path, metavar="SNAPSHOT_DIR")
    args = parser.parse_args()
    try:
        if args.verify:
            verify(args.verify)
        else:
            folder = acquire(Path.cwd())
            print(f"Snapshot: {folder}")
            verify(folder)
    except (OSError, ValueError, KeyError, BadZipFile, HTTPException, RuntimeError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
