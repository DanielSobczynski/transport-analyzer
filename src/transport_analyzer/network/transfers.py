"""Directed walking transfers and optional unrestricted path inspection."""

import argparse
import json
import math
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import geopandas as gpd
import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from scipy.sparse import load_npz
from scipy.sparse.csgraph import dijkstra
from scipy.spatial import cKDTree
from shapely.geometry import LineString

from transport_analyzer.settings import load_settings


def edges(stops, graph, routing):
    radius = routing.max_transfer_walk_m
    factor = 3.6 / routing.walking_speed_kmh
    active = stops.loc[stops.has_calls & stops.node_idx.notna()].reset_index(drop=True)
    coords = np.column_stack([active.x_m, active.y_m])
    candidates = cKDTree(coords).query_pairs(radius + 1e-7, output_type="ndarray")
    by_node = {}
    count = 0
    rows = list(active.itertuples())
    for i, j in candidates:
        a, b = rows[i], rows[j]
        if a.nearest_wcc != b.nearest_wcc:
            continue
        count += 1
        for start, end in ((a, b), (b, a)):
            by_node.setdefault(int(start.node_idx), []).append((start, end))
    records = []
    for node, pairs in by_node.items():
        dist = dijkstra(graph, directed=True, indices=node, limit=radius * factor + 1e-7)
        for a, b in pairs:
            network = float(dist[int(b.node_idx)]) / factor
            total = network + a.connector_m + b.connector_m
            if total > radius + 1e-7:
                continue
            total = min(total, float(radius))
            walk = math.ceil(round(total * factor, 9))
            records.append(
                (
                    a.physical_key,
                    b.physical_key,
                    network,
                    total,
                    walk,
                    max(walk, routing.min_transfer_s),
                )
            )
    result = pd.DataFrame(
        records,
        columns=["from_stop", "to_stop", "network_m", "total_m", "walk_s", "transfer_s"],
    ).astype(
        {
            "from_stop": "int32",
            "to_stop": "int32",
            "network_m": "float64",
            "total_m": "float64",
            "walk_s": "int32",
            "transfer_s": "int32",
        }
    )
    return result.sort_values(["from_stop", "to_stop"]).reset_index(drop=True), {
        "candidate_pairs": len(candidates),
        "same_wcc_pairs": count,
        "searches": len(by_node),
    }


def pack(table, max_key):
    counts = np.bincount(table.from_stop.to_numpy(), minlength=max_key + 1)
    return {
        "indptr": np.r_[0, counts.cumsum()],
        "to_stop": table.to_stop.to_numpy(),
        "transfer_s": table.transfer_s.to_numpy(),
        "walk_s": table.walk_s.to_numpy(),
    }


def trace(stops, graph, nodes, keys, speed, out):
    if keys[0] == keys[1]:
        raise ValueError("Choose distinct physical keys")
    a, b = stops.set_index("physical_key").loc[list(keys)].itertuples()
    if pd.isna(a.node_idx) or pd.isna(b.node_idx):
        raise ValueError("Both endpoints must be snapped")
    start, end = int(a.node_idx), int(b.node_idx)
    dist, prev = dijkstra(graph, directed=True, indices=start, return_predecessors=True)
    if not np.isfinite(dist[end]):
        return {"keys": list(keys), "reachable": False}
    path = [end]
    while path[-1] != start:
        path.append(int(prev[path[-1]]))
    path.reverse()
    xy = nodes.loc[path, ["x", "y"]].to_numpy()
    geometry = LineString([(a.x_m, a.y_m), *xy, (b.x_m, b.y_m)])
    direct = math.hypot(a.x_m - b.x_m, a.y_m - b.y_m)
    network = float(dist[end]) * speed / 3.6
    total = network + a.connector_m + b.connector_m
    if not math.isclose(geometry.length, total, abs_tol=1e-5):
        raise ValueError("Path geometry disagrees with graph costs")
    if total > 0:
        gpd.GeoDataFrame(
            {"kind": ["walk", "direct"], "distance_m": [total, direct]},
            geometry=[geometry, LineString([(a.x_m, a.y_m), (b.x_m, b.y_m)])],
            crs=2180,
        ).loc[lambda f: f.distance_m > 0].to_parquet(out / "trace.parquet", index=False)
    nodes.loc[path, ["node_id", "x", "y"]].to_csv(
        out / "trace_nodes.csv", index_label="node_idx"
    )
    return {
        "keys": list(keys),
        "reachable": True,
        "network_m": round(network, 2),
        "total_m": round(total, 2),
        "direct_m": round(direct, 2),
        "path_nodes": len(path),
    }


def read(path):
    return json.loads((path / "summary.json").read_text(encoding="utf-8"))


def build(root, snap, out, routing, keys=None):
    tic = perf_counter()
    meta = read(snap)
    topology = root / "topology" / meta["topology_build"]
    topo = read(topology)
    if (
        any(topo[k] != meta[k] for k in ("snapshot", "gtfs_build", "walk_build"))
        or meta["walking_speed_kmh"] != routing.walking_speed_kmh
    ):
        raise ValueError("Incompatible builds or speed")
    graph = load_npz(topology / "walk_seconds.npz")
    nodes = (
        pq.read_table(
            topology / "node_topology.parquet", columns=["node_idx", "node_id", "x", "y", "wcc"]
        )
        .to_pandas()
        .set_index("node_idx")
    )
    stops = gpd.read_parquet(snap / "stops.parquet")
    if (
        graph.shape != (len(nodes), len(nodes))
        or graph.nnz != topo["unique_arcs"]
        or not np.array_equal(nodes.index, np.arange(len(nodes)))
    ):
        raise ValueError("Invalid graph mapping")
    if not np.array_equal(np.sort(stops.physical_key), np.arange(1, len(stops) + 1)):
        raise ValueError("Expected complete one-based GTFS keys")
    attached = stops.loc[stops.node_idx.notna()]
    n = nodes.loc[attached.node_idx.to_numpy(dtype=int)]
    offsets = np.hypot(
        attached.x_m.to_numpy() - n.x.to_numpy(), attached.y_m.to_numpy() - n.y.to_numpy()
    )
    if (
        not np.array_equal(n.node_id, attached.node_id)
        or not np.array_equal(n.wcc, attached.nearest_wcc)
        or not np.allclose(offsets, attached.connector_m, rtol=0, atol=1e-6)
    ):
        raise ValueError("Invalid connector mapping")
    table, stats = edges(stops, graph, routing)
    arrays = pack(table, len(stops))
    arcs = set(zip(table.from_stop, table.to_stop, strict=True))
    active = stops.loc[stops.has_calls].copy()
    active["outgoing"] = np.diff(arrays["indptr"])[active.physical_key]
    active["incoming"] = np.bincount(table.to_stop, minlength=len(stops) + 1)[
        active.physical_key
    ]
    out.mkdir()
    active.to_parquet(out / "transfer_stops.parquet", index=False)
    table.to_parquet(out / "transfers.parquet", index=False)
    np.savez_compressed(out / "transfers.npz", **arrays)
    report = {
        k: meta[k]
        for k in (
            "snapshot",
            "gtfs_build",
            "walk_build",
            "topology_build",
            "walking_speed_kmh",
            "attribution",
        )
    }
    report.update(
        snap_build=snap.name,
        limit_m=routing.max_transfer_walk_m,
        min_transfer_s=routing.min_transfer_s,
        called_stops=len(active),
        unsnapped=int(active.node_idx.isna().sum()),
        **stats,
        directed_transfers=len(arcs),
        one_way_arcs=sum((b, a) not in arcs for a, b in arcs),
        no_outgoing=int((active.outgoing == 0).sum()),
        no_incoming=int((active.incoming == 0).sum()),
        max_outgoing=int(active.outgoing.max()) if len(active) else 0,
        minimum_applied=int((table.walk_s < table.transfer_s).sum()),
    )
    if keys:
        report["trace"] = trace(stops, graph, nodes, keys, routing.walking_speed_kmh, out)
        report["trace"]["in_graph"] = tuple(keys) in arcs
    report["seconds"] = round(perf_counter() - tic, 2)
    (out / "summary.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snap", type=Path, required=True)
    parser.add_argument("--trace", type=int, nargs=2, metavar=("FROM", "TO"))
    args = parser.parse_args()
    _, routing = load_settings(Path.cwd())
    root = Path("data/processed")
    parent = root / "transfers"
    parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=parent) as tmp:
        out = Path(tmp) / "result"
        report = build(root, args.snap, out, routing, args.trace)
        print(json.dumps(report, indent=2))
        print("Saved", out.rename(parent / datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")))


if __name__ == "__main__":
    main()
