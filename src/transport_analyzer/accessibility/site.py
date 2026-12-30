"""Assemble the static Transport Analyzer site from a verified pilot and dense run."""

import argparse
import csv
import hashlib
import json
import shutil
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from transport_analyzer.gtfs.time import service_seconds

FIELDS = ("residents", "city_residents", "poi", "city_poi")


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def pack_profiles(manifest, rows):
    series = {}
    for row in rows:
        key = (int(row["origin_idx"]), row["date"], int(row["minutes"]))
        start = service_seconds(row["start"])
        index, rem = divmod(start - 21600, 300)
        values = [int(row[f]) for f in FIELDS]
        if rem or not 0 <= index < 193 or min(values) < 0:
            raise ValueError("Invalid sample")
        arr = series.setdefault(key, [None] * 193)
        if arr[index] is not None:
            raise ValueError("Duplicate sample")
        arr[index] = values
    expected = set()
    seen = set()
    for s in manifest["scenarios"]:
        k = (s["origin_idx"], s["date"], s["start"])
        if k in seen:
            raise ValueError("Duplicate map scenario")
        seen.add(k)
        i, r = divmod(service_seconds(s["start"]) - 21600, 300)
        if r or not 0 <= i < 193:
            raise ValueError("Map time outside profile")
        for m in manifest["thresholds_min"]:
            key = (*k[:2], m)
            expected.add(key)
            matched = [a for a in s["metrics"] if a["minutes"] == m and a["mode"] == "combined"]
            if (
                len(matched) != 1
                or key not in series
                or series[key][i] != [matched[0][f] for f in FIELDS]
            ):
                raise ValueError(f"Map and profile disagree at {k} / {m}")
    if not seen or expected != set(series) or any(None in a for a in series.values()):
        raise ValueError("Incomplete profile coverage")
    return {"fields": FIELDS, "series": {"|".join(map(str, k)): a for k, a in series.items()}}


def build(pilot, dense, out, pbf=None):
    info = read(pilot / "summary.json")
    meta = read(dense / "summary.json")
    if meta["pilot"] != pilot.name or any(
        info[k] != meta[k]
        for k in (
            "snapshot",
            "access_build",
            "gtfs_build",
            "origins",
            "policy",
            "minimum_s",
            "baseline",
        )
    ):
        raise ValueError("Choose the Sprint 5 report referenced by the dense run")
    source = pilot / "web/data"
    catalog = read(source / "manifest.json")
    if (
        catalog["schema"] != 1
        or catalog["snapshot"] != info["snapshot"]
        or catalog["access_build"] != info["access_build"]
        or len(catalog["scenarios"]) != info["scenarios"]
    ):
        raise ValueError("Unexpected web catalogue")
    with (dense / "profiles.csv").open(encoding="utf-8-sig", newline="") as f:
        profiles = pack_profiles(catalog, csv.DictReader(f))
    shutil.copytree("web/app", out)
    shutil.copyfile("web/data-reader.mjs", out / "data-reader.mjs")
    data = out / "data"
    data.mkdir()
    for item in [*catalog["layers"].values(), *(s["times"] for s in catalog["scenarios"])]:
        filename = item["file"]
        if Path(filename).name != filename:
            raise ValueError("Invalid asset name")
        content = (source / filename).read_bytes()
        if (
            len(content) != item["bytes"]
            or hashlib.sha256(content).hexdigest() != item["sha256"]
        ):
            raise ValueError(f"Invalid asset {filename}")
        (data / filename).write_bytes(content)
    roads = Path("data/processed/access") / info["access_build"] / "summary.json"
    if roads.exists():
        path = Path("data/processed/walk") / read(roads)["walk_build"] / "edges.parquet"
        if path.exists():
            add_context(path, data, catalog)
    if pbf is not None:
        from transport_analyzer.accessibility.context import extract

        print("Extracting local OSM map context...")
        extract(pbf, data, catalog)
    catalog["minimum_s"] = info["minimum_s"]
    catalog["policy"] = info["policy"]
    (data / "manifest.json").write_text(
        json.dumps(catalog, ensure_ascii=False), encoding="utf-8"
    )
    (data / "profiles.json").write_text(
        json.dumps(profiles, separators=(",", ":")), encoding="utf-8"
    )
    (out / ".nojekyll").touch()
    return len(catalog["scenarios"]), len(profiles["series"])


def add_context(path, data, catalog):
    import geopandas as gpd
    import pyarrow.parquet as pq
    import shapely

    from transport_analyzer.accessibility.export import asset, layer

    classes = ["primary", "secondary", "tertiary", "residential", "living_street", "pedestrian"]
    table = pq.read_table(
        path, columns=["way_id", "segment", "geometry"], filters=[("highway", "in", classes)]
    )
    if not len(table):
        return
    frame = table.to_pandas().drop_duplicates(["way_id", "segment"])
    shapes = shapely.from_wkb(frame.geometry.to_numpy())
    grouped = (
        gpd.GeoSeries(shapes, crs=2180)
        .groupby(frame.way_id.to_numpy())
        .agg(lambda group: shapely.line_merge(shapely.multilinestrings(group.to_numpy())))
    )
    roads = gpd.GeoDataFrame(
        {"point_idx": range(len(grouped))}, geometry=grouped.reset_index(drop=True), crs=2180
    )
    roads.geometry = roads.simplify(6)
    roads = roads[roads.length > 15]
    catalog["layers"]["streets"] = asset(data, "streets", "geojson", layer(roads, []))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--temporal", type=Path, required=True)
    parser.add_argument("--dense", type=Path, required=True)
    parser.add_argument("--pbf", type=Path, help="Local OSM extract for geographic context")
    args = parser.parse_args()
    parent = Path("data/reports/site")
    parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=parent) as tmp:
        out = Path(tmp) / "site"
        count, profiles = build(args.temporal, args.dense, out, args.pbf)
        saved = out.rename(parent / datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ"))
    print(f"{count} maps | {profiles} profiles | {profiles * 193} samples in complete series")
    print("Saved", saved)


if __name__ == "__main__":
    main()
