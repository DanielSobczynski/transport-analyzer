"""Audit unresolved GTFS platform groups without changing timetable keys."""

import argparse
import csv
import json
from collections import Counter
from datetime import UTC, datetime
from itertools import combinations
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import geopandas as gpd
import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from scipy.sparse import load_npz
from scipy.sparse.csgraph import dijkstra

from transport_analyzer.gtfs.integrate import fingerprint
from transport_analyzer.settings import load_settings


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def compare(a, b, graph, speed, limit):
    offset = float(a.geometry.distance(b.geometry))
    row = {
        "stop_code": a.stop_code,
        "a": a.stop_uid,
        "b": b.stop_uid,
        "offset_m": offset,
        "ab_m": None,
        "ba_m": None,
    }
    if pd.isna(a.node_idx) or pd.isna(b.node_idx):
        row["relation"] = "unsnapped"
    elif a.nearest_wcc != b.nearest_wcc:
        row["relation"] = "different_wcc"
    else:
        connector = float(a.connector_m + b.connector_m)
        for start, end, key in [(a, b, "ab_m"), (b, a, "ba_m")]:
            if connector > limit:
                continue
            seconds = 0.0
            if start.node_idx != end.node_idx:
                seconds = dijkstra(
                    graph, directed=True, indices=int(start.node_idx), limit=limit * 3.6 / speed
                )[int(end.node_idx)]
            distance = connector + float(seconds) * speed / 3.6
            if distance <= limit + 1e-8:
                row[key] = distance
        if row["ab_m"] is None or row["ba_m"] is None:
            row["relation"] = "outside_budget_or_unreachable"
        elif a.node_idx == b.node_idx:
            row["relation"] = "same_node"
        else:
            row["relation"] = "walkable_both"
    return row


def classify(rows, pairs, status, pending):
    flags = []
    if status == "stale" or pending:
        flags.append("existing_rule")
    if len({r.feed for r in rows}) != len(rows):
        flags.append("repeated_feed")
    if len({r.stop_name for r in rows}) != 1 or not rows[0].stop_name:
        flags.append("name_conflict")
    if max(p["offset_m"] for p in pairs) > 25:
        flags.append("offset_gt_25m")
    if any(r.review for r in rows):
        flags.append("snap_review")
    for kind in ("unsnapped", "different_wcc", "outside_budget_or_unreachable"):
        if any(p["relation"] == kind for p in pairs):
            flags.append(kind)
    if flags:
        return "priority", ",".join(flags)
    if all(p["relation"] == "same_node" for p in pairs):
        return "same_node_candidate", ""
    return "inspect", ""


def build(root, snap, out, speed, limit):
    tic = perf_counter()
    meta = read(snap / "summary.json")
    gtfs = root / meta["snapshot"] / meta["gtfs_build"]
    topology = root / "topology" / meta["topology_build"]
    topo = read(topology / "summary.json")
    if (
        any(meta[k] != topo[k] for k in ("snapshot", "gtfs_build", "walk_build"))
        or speed != meta["walking_speed_kmh"]
    ):
        raise ValueError("Incompatible builds or walking speed")
    graph = load_npz(topology / "walk_seconds.npz")
    if graph.shape != (topo["nodes"], topo["nodes"]) or graph.nnz != topo["unique_arcs"]:
        raise ValueError("Unexpected topology matrix")
    stops = gpd.read_parquet(snap / "stops.parquet")
    if stops.crs.to_epsg() != 2180 or not stops.physical_key.is_unique:
        raise ValueError("Expected distinct physical keys in EPSG:2180")
    selected = stops.loc[stops.match_status.isin(["review", "stale"])].copy()
    nodes = pq.read_table(topology / "node_topology.parquet", columns=["node_id", "node_idx"])
    attached = selected.loc[selected.node_idx.notna()]
    idx = attached.node_idx.to_numpy(dtype=np.int64)
    if (
        (idx < 0).any()
        or (idx >= len(nodes)).any()
        or not np.array_equal(nodes["node_idx"].to_numpy()[idx], idx)
        or not np.array_equal(
            nodes["node_id"].to_numpy()[idx], attached.node_id.to_numpy(dtype=np.int64)
        )
    ):
        raise ValueError("Invalid node mapping")
    src = pq.read_table(
        gtfs / "source_stops.parquet",
        columns=[
            "physical_key",
            "stop_uid",
            "feed",
            "stop_id",
            "stop_code",
            "stop_name",
            "stop_lon",
            "stop_lat",
        ],
    ).to_pandas()
    src = src.loc[src.physical_key.isin(selected.physical_key)]
    points = selected.merge(
        src, on=["physical_key", "stop_code", "stop_name"], validate="one_to_one"
    )
    with (gtfs / "review.csv").open(encoding="utf-8-sig", newline="") as f:
        review = list(csv.DictReader(f))
    with (gtfs / "stop_overrides.csv").open(encoding="utf-8-sig", newline="") as f:
        rules = {r["stop_code"]: r["notes"] for r in csv.DictReader(f)}
    if (
        len(points) != len(selected)
        or len(points) != sum(int(r["records"]) for r in review)
        or len(review) != points.stop_code.nunique()
    ):
        raise ValueError("Review and snapshot disagree")
    groups = []
    pairs = []
    for record in review:
        code = record["stop_code"]
        rows = list(points.loc[points.stop_code == code].sort_values("stop_uid").itertuples())
        raw = [
            (r.feed, r.stop_id, code, r.stop_name, float(r.stop_lon), float(r.stop_lat))
            for r in rows
        ]
        if (
            len(rows) < 2
            or len(rows) != int(record["records"])
            or fingerprint(raw) != record["group_hash"]
        ):
            raise ValueError(f"Stale review group {code}")
        checks = [compare(a, b, graph, speed, limit) for a, b in combinations(rows, 2)]
        level, flags = classify(rows, checks, record["status"], code in rules)
        groups.append(
            {
                **record,
                "queue": level,
                "flags": flags,
                "max_offset_m": max(p["offset_m"] for p in checks),
                "members": ",".join(r.stop_uid for r in rows),
                "notes": rules.get(code, ""),
            }
        )
        pairs.extend(checks)
    out.mkdir()
    table = pd.DataFrame(
        groups,
        columns=[
            "stop_code",
            "stop_name",
            "queue",
            "flags",
            "max_offset_m",
            "members",
            "notes",
            "records",
            "status",
            "group_hash",
        ],
    )
    table.sort_values("max_offset_m", ascending=False).to_csv(
        out / "groups.csv", index=False, encoding="utf-8-sig"
    )
    pd.DataFrame(
        pairs, columns=["stop_code", "a", "b", "offset_m", "ab_m", "ba_m", "relation"]
    ).to_csv(out / "pairs.csv", index=False, encoding="utf-8-sig")
    points.merge(
        table[["stop_code", "queue", "flags", "max_offset_m"]],
        on="stop_code",
        validate="many_to_one",
    ).to_parquet(out / "review_points.parquet", index=False)
    report = {
        k: meta[k]
        for k in ("snapshot", "gtfs_build", "walk_build", "topology_build", "attribution")
    }
    report.update(
        snap_build=snap.name,
        limit_m=limit,
        walking_speed_kmh=speed,
        groups=len(groups),
        records=len(points),
        pairs=len(pairs),
        merged=0,
        queues=dict(Counter(g["queue"] for g in groups)),
        relations=dict(Counter(p["relation"] for p in pairs)),
        flags=dict(Counter(f for g in groups for f in g["flags"].split(",") if f)),
        seconds=round(perf_counter() - tic, 2),
    )
    (out / "summary.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snap", required=True, type=Path)
    args = parser.parse_args()
    _, routing = load_settings(Path.cwd())
    root = Path("data/processed")
    parent = root / "reconciliation"
    parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=parent) as tmp:
        out = Path(tmp) / "result"
        report = build(
            root, args.snap, out, routing.walking_speed_kmh, routing.max_transfer_walk_m
        )
        print(json.dumps(report, indent=2))
        print("Saved", out.rename(parent / datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")))


if __name__ == "__main__":
    main()
