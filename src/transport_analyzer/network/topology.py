"""Audit directed pedestrian connectivity and GTFS proximity before snapping."""

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from scipy.sparse import csr_matrix, save_npz
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree


def dense(ids, values):
    idx = np.searchsorted(ids, values)
    if (idx >= len(ids)).any() or not np.array_equal(ids[idx], values):
        raise ValueError("Unknown edge endpoint")
    return idx.astype(np.int32)


def adjacency(ids, edges, speed):
    if not len(ids) or ids.dtype.kind != "i" or np.any(ids[1:] <= ids[:-1]):
        raise ValueError("Expected sorted unique integer node IDs")
    if not len(edges) or any(c.null_count for c in edges.columns):
        raise ValueError("Empty edge table or missing values")
    u = dense(ids, edges["u"].to_numpy())
    v = dense(ids, edges["v"].to_numpy())
    if (u == v).any():
        raise ValueError("Self-loop")
    length = edges["length_m"].to_numpy()
    cost = edges["walk_s"].to_numpy()
    for values in (length, cost, np.asarray(speed)):
        if not np.isfinite(values).all() or (values <= 0).any():
            raise ValueError("Invalid walking cost, length or speed")
    if not np.allclose(cost, length * 3.6 / speed, atol=1e-8, rtol=1e-8):
        raise ValueError("Cost inconsistent with walking speed")
    # Sort by origin, destination, then time. COO conversion would sum parallel costs.
    order = np.lexsort((cost, v, u))
    a, b = u[order], v[order]
    first = np.flatnonzero(np.r_[True, (a[1:] != a[:-1]) | (b[1:] != b[:-1])])
    multiplicity = np.diff(np.r_[first, len(order)])
    graph = csr_matrix((cost[order[first]], (a[first], b[first])), shape=(len(ids), len(ids)))
    return graph, {
        "unique_arcs": int(graph.nnz),
        "parallel_pairs": int((multiplicity > 1).sum()),
        "extra_parallel_edges": len(edges) - int(graph.nnz),
        "csr_bytes": sum(x.nbytes for x in (graph.data, graph.indices, graph.indptr)),
    }


def describe(graph):
    fields = {}
    stats = {}
    for mode, name in (("weak", "wcc"), ("strong", "scc")):
        count, labels = connected_components(graph, directed=True, connection=mode)
        sizes = np.bincount(labels)
        largest = int(sizes.argmax())
        fields[name] = labels
        fields[name + "_size"] = sizes[labels].astype(np.int32)
        fields["main_" + name] = labels == largest
        stats[name] = {
            "count": int(count),
            "largest_nodes": int(sizes.max()),
            "largest_pct": round(100 * int(sizes.max()) / len(labels), 3),
            "outside_largest": int(len(labels) - sizes.max()),
            "top5": sorted(sizes.tolist(), reverse=True)[:5],
        }
    degree = np.diff(graph.maximum(graph.T).indptr)
    fields.update(
        degree=degree,
        out_degree=np.diff(graph.indptr),
        in_degree=np.bincount(graph.indices, minlength=graph.shape[0]).astype(np.int32),
    )
    stats.update(
        dead_ends=int((degree == 1).sum()),
        isolates=int((degree == 0).sum()),
        degree_histogram={str(i): int(n) for i, n in enumerate(np.bincount(degree)) if n},
    )
    return fields, stats


def enrich(table, fields):
    for name, values in fields.items():
        table = table.append_column(name, pa.array(values))
    return table


def coverage(gtfs, nodes, xy, fields, out):
    stops = pq.read_table(gtfs / "physical_stops.parquet")
    source = pq.read_table(gtfs / "source_stops.parquet", columns=["physical_key", "has_calls"])
    used = source.filter(source["has_calls"])["physical_key"].to_numpy()
    active = np.isin(stops["physical_key"].to_numpy(), used)
    points = np.column_stack([stops[k].to_numpy() for k in ("x_m", "y_m")])
    distance, idx = cKDTree(xy).query(points)
    main = fields["main_wcc"]
    on_main = main[idx]
    to_main = distance.copy()
    if not on_main.all():
        to_main[~on_main] = cKDTree(xy[main]).query(points[~on_main])[0]
    table = enrich(
        stops,
        {
            "has_calls": active,
            "nearest_id": nodes["node_id"].to_numpy()[idx],
            "nearest_m": distance,
            "nearest_main_wcc": on_main,
            "nearest_wcc_size": fields["wcc_size"][idx],
            "main_wcc_m": to_main,
        },
    )
    pq.write_table(table, out / "stop_proximity.parquet", compression="zstd")
    return {
        "physical_stops": len(stops),
        "with_calls": int(active.sum()),
        "called_nearest_outside_main": int((active & ~on_main).sum()),
        "called_over_100m": int((active & (distance > 100)).sum()),
        "called_over_100m_from_main": int((active & (to_main > 100)).sum()),
        "called_p95_m": round(float(np.percentile(distance[active], 95)), 2)
        if active.any()
        else None,
    }


def audit(walk, gtfs, out):
    tic = perf_counter()
    meta = json.loads((walk / "summary.json").read_text(encoding="utf-8"))
    nodes = pq.read_table(walk / "nodes.parquet").sort_by("node_id")
    edges = pq.read_table(walk / "edges.parquet", columns=["u", "v", "length_m", "walk_s"])
    if (len(nodes), len(edges)) != (meta["nodes"], meta["directed_edges"]):
        raise ValueError("Walk summary count mismatch")
    xy = np.column_stack([nodes[k].to_numpy() for k in ("x", "y")])
    if not np.isfinite(xy).all():
        raise ValueError("Invalid coordinates")
    graph, stats = adjacency(nodes["node_id"].to_numpy(), edges, meta["walking_speed_kmh"])
    del edges
    fields, components = describe(graph)
    out.mkdir()
    fields["node_idx"] = np.arange(len(nodes), dtype=np.int32)
    save_npz(out / "walk_seconds.npz", graph)
    pq.write_table(enrich(nodes, fields), out / "node_topology.parquet", compression="zstd")
    report = {
        "walk_build": walk.name,
        "gtfs_build": gtfs.name,
        "snapshot": gtfs.parent.name,
        "nodes": len(nodes),
        "directed_edges": meta["directed_edges"],
        **stats,
        **components,
        "proximity": coverage(gtfs, nodes, xy, fields, out),
        "seconds": round(perf_counter() - tic, 2),
        "attribution": meta["attribution"],
    }
    (out / "summary.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--walk", type=Path, required=True)
    parser.add_argument("--gtfs", type=Path, required=True)
    args = parser.parse_args()
    parent = Path("data/processed/topology")
    parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=parent) as tmp:
        out = Path(tmp) / "result"
        report = audit(args.walk, args.gtfs, out)
        print(json.dumps(report, indent=2))
        print("Saved", out.rename(parent / datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")))


if __name__ == "__main__":
    main()
