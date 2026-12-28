"""Directed first and last mile links for demand and POI points."""

import argparse
import json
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

from transport_analyzer.network.transfers import read
from transport_analyzer.settings import load_settings


def validate(frame, nodes):
    attached = frame.loc[frame.node_idx.notna()]
    idx = attached.node_idx.to_numpy(dtype=int)
    if (idx < 0).any() or (idx >= len(nodes)).any() or frame.crs.to_epsg() != 2180:
        raise ValueError("Invalid node index or point CRS")
    n = nodes.iloc[idx]
    distance = np.hypot(
        attached.geometry.x.to_numpy() - n.x.to_numpy(),
        attached.geometry.y.to_numpy() - n.y.to_numpy(),
    )
    if not np.array_equal(n.node_id, attached.node_id) or not np.allclose(
        distance, attached.connector_m, rtol=0, atol=0.001
    ):
        raise ValueError("Connector and topology disagree")


def endpoints(frames, nodes, limits):
    parts = []
    offset = 0
    for name, frame in frames.items():
        frame["point_idx"] = np.arange(offset, offset + len(frame), dtype=np.int32)
        offset += len(frame)
        part = frame.loc[
            frame.node_idx.notna(), ["point_idx", "node_idx", "connector_m"]
        ].copy()
        part["alternative"] = False
        parts.append(part)
        local = frame.loc[(frame.snap_status == "local") & (frame.main_wcc_m <= limits[name])]
        idx = pd.Index(nodes.node_id).get_indexer(local.main_node_id)
        if (idx < 0).any() or not nodes.main_wcc.to_numpy()[idx].all():
            raise ValueError("Invalid alternative main component node")
        parts.append(
            pd.DataFrame(
                {
                    "point_idx": local.point_idx,
                    "node_idx": idx,
                    "connector_m": local.main_wcc_m,
                    "alternative": True,
                }
            )
        )
    return pd.concat(parts, ignore_index=True), offset


def links(graph, xy, points, stops, limit, speed):
    # The caller transposes the directed graph for point-to-stop searches.
    factor = 3.6 / speed
    idx = points.node_idx.to_numpy(dtype=int)
    tree = cKDTree(xy[idx])
    connector = points.connector_m.to_numpy(dtype=float)
    batches = []
    for node, group in stops.groupby("node_idx"):
        candidates = np.asarray(tree.query_ball_point(xy[node], limit + 1e-7), dtype=int)
        if not len(candidates):
            continue
        dist = dijkstra(graph, directed=True, indices=int(node), limit=limit * factor + 1e-7)
        base = dist[idx[candidates]] / factor + connector[candidates]
        for stop in group.itertuples():
            total = base + stop.connector_m
            keep = total <= limit + 1e-7
            if keep.any():
                rows = points.iloc[candidates[keep]][["point_idx", "alternative"]].copy()
                rows["physical_key"] = stop.physical_key
                rows["total_m"] = np.minimum(total[keep], limit)
                batches.append(rows)
    columns = ["point_idx", "alternative", "physical_key", "total_m"]
    result = pd.concat(batches, ignore_index=True) if batches else pd.DataFrame(columns=columns)
    result = result.astype(
        {"point_idx": "int32", "physical_key": "int32", "alternative": bool, "total_m": float}
    )
    result["walk_s"] = np.ceil(np.round(result.total_m * factor, 9)).astype("int32")
    return result


def pack(out, name, table, size):
    source, target = (
        ("point_idx", "physical_key") if name == "access" else ("physical_key", "point_idx")
    )
    table = table.sort_values([source, target], ignore_index=True)
    table.to_parquet(out / f"{name}.parquet", index=False)
    counts = np.bincount(table[source].to_numpy(), minlength=size)
    np.savez_compressed(
        out / f"{name}.npz",
        indptr=np.r_[0, counts.cumsum()],
        indices=table[target].to_numpy(),
        walk_s=table.walk_s.to_numpy(),
    )


def describe(frame, name):
    hit = frame[name + "_count"] > 0
    missing = frame.node_idx.isna()
    alt = (~hit) & frame[name + "_alt_s"].notna()
    stats = {
        "points": len(frame),
        "reached": int(hit.sum()),
        "unsnapped": int(missing.sum()),
        "no_link": int((~hit & ~missing).sum()),
        "alternative_only": int(alt.sum()),
    }
    if "population" in frame:
        pop = frame.population
        stats.update(
            residents=int(pop.sum()),
            reached_residents=int(pop[hit].sum()),
            unsnapped_residents=int(pop[missing].sum()),
            no_link_residents=int(pop[~hit & ~missing].sum()),
            alternative_only_residents=int(pop[alt].sum()),
        )
    return stats


def build(root, transfers, out, routing):
    tic = perf_counter()
    meta = read(transfers)
    snap = root / "snapping" / meta["snap_build"]
    topology = root / "topology" / meta["topology_build"]
    sm = read(snap)
    tm = read(topology)
    fields = ["snapshot", "gtfs_build", "walk_build"]
    if (
        any(meta[k] != sm[k] or sm[k] != tm[k] for k in fields)
        or meta["topology_build"] != sm["topology_build"]
        or not (
            meta["walking_speed_kmh"] == sm["walking_speed_kmh"] == routing.walking_speed_kmh
        )
    ):
        raise ValueError("Incompatible builds or walking speed")
    graph = load_npz(topology / "walk_seconds.npz")
    nodes = pq.read_table(
        topology / "node_topology.parquet",
        columns=["node_idx", "node_id", "main_wcc", "x", "y"],
    ).to_pandas()
    if (
        graph.shape != (len(nodes), len(nodes))
        or graph.nnz != tm["unique_arcs"]
        or not np.array_equal(nodes.node_idx, np.arange(len(nodes)))
    ):
        raise ValueError("Invalid graph mapping")
    stops = gpd.read_parquet(transfers / "transfer_stops.parquet")
    frames = {k: gpd.read_parquet(snap / f"{k}.parquet") for k in ("demand", "poi")}
    if (
        len(stops) != meta["called_stops"]
        or not stops.physical_key.is_unique
        or not stops.has_calls.all()
    ):
        raise ValueError("Unexpected stop set")
    for frame in [stops, *frames.values()]:
        validate(frame, nodes)
    points, size = endpoints(frames, nodes, sm["limits_m"])
    xy = nodes[["x", "y"]].to_numpy()
    out.mkdir()
    report = {
        k: meta[k]
        for k in [*fields, "snap_build", "topology_build", "walking_speed_kmh", "attribution"]
    }
    report.update(transfer_build=transfers.name, called_stops=len(stops), points=size)
    for name, matrix, limit in [
        ("access", graph.T.tocsr(), routing.max_access_m),
        ("egress", graph, routing.max_egress_m),
    ]:
        print(f"Computing {name} up to {limit} m...", flush=True)
        all_links = links(matrix, xy, points, stops, limit, routing.walking_speed_kmh)
        alt = all_links.loc[all_links.alternative].groupby("point_idx").walk_s.min()
        baseline = all_links.loc[~all_links.alternative].drop(columns="alternative")
        pack(out, name, baseline, size if name == "access" else sm["stops"]["total"] + 1)
        grouped = baseline.groupby("point_idx").walk_s
        counts, best = grouped.size(), grouped.min()
        stats = {
            "limit_m": limit,
            "links": len(baseline),
            "linked_stops": int(baseline.physical_key.nunique()),
        }
        for key, f in frames.items():
            f[name + "_count"] = f.point_idx.map(counts).fillna(0).astype("int32")
            f[name + "_best_s"] = f.point_idx.map(best).astype("Int32")
            f[name + "_alt_s"] = f.point_idx.map(alt).astype("Int32")
            stats[key] = describe(f, name)
            stats["city_" + key] = describe(f.loc[f.in_city], name)
        report[name] = stats
    for key, f in frames.items():
        f.to_parquet(out / f"{key}.parquet", index=False)
    report["seconds"] = round(perf_counter() - tic, 2)
    (out / "summary.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--transfers", type=Path, required=True)
    args = parser.parse_args()
    _, routing = load_settings(Path.cwd())
    root = Path("data/processed")
    parent = root / "access"
    parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=parent) as tmp:
        out = Path(tmp) / "result"
        report = build(root, args.transfers, out, routing)
        print(json.dumps(report, indent=2))
        print("Saved", out.rename(parent / datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")))


if __name__ == "__main__":
    main()
