"""Audit neighbouring cells, walking connectivity and selected saved journeys."""

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

import geopandas as gpd
import numpy as np
import osmium
import pandas as pd
import pyarrow.parquet as pq
import shapely
from scipy.sparse import load_npz
from scipy.spatial import cKDTree

from transport_analyzer.accessibility.population import load
from transport_analyzer.network.transfers import read
from transport_analyzer.network.walk import digest
from transport_analyzer.routing.journey import reconstruct
from transport_analyzer.routing.multimodal import walking_times
from transport_analyzer.settings import load_settings


def neighbours(cells, limit):
    """Use native 125 m grid centres, excluding corner contacts and gaps."""
    if limit <= 0:
        raise ValueError("Choose a positive jump threshold")
    centers = cells.to_crs(3035).centroid
    xy = np.column_stack([centers.x, centers.y])
    pairs = cKDTree(xy).query_pairs(125.5, output_type="ndarray")
    i, j = pairs.T
    delta = np.sort(np.abs(xy[i] - xy[j]), axis=1)
    if not np.allclose(delta, [0, 125], rtol=0, atol=0.5):
        raise ValueError("Unexpected grid spacing")
    times = cells.best_s.to_numpy(dtype=float, na_value=np.nan)
    jump = np.abs(times[i] - times[j])
    boundary = np.isnan(times[i]) ^ np.isnan(times[j])
    keep = boundary | (jump >= limit)
    ids = cells.point_idx.to_numpy()
    a, b = i[keep], j[keep]
    geom = shapely.linestrings(xy[pairs[keep]]) if len(a) else []
    links = gpd.GeoDataFrame(
        {
            "point_a": ids[a],
            "point_b": ids[b],
            "a_s": times[a],
            "b_s": times[b],
            "jump_s": jump[keep],
            "kind": np.where(boundary[keep], "reach_edge", "time_jump"),
        },
        geometry=geom,
        crs=3035,
    ).to_crs(2180)
    return links, len(pairs)


def audit(cells, points, origin, graph, horizon, limit):
    if not np.array_equal(points.index, np.arange(len(points))) or origin not in points.index:
        raise ValueError("Invalid point index")
    if not cells.point_idx.is_unique:
        raise ValueError("Inconsistent demand mapping")
    matched = points.loc[cells.point_idx].reset_index(drop=True)
    cells = cells.reset_index(drop=True).copy()
    if (
        not np.array_equal(cells.grid_id, matched.grid_id)
        or not cells.geometry.covers(matched.geometry, align=False).all()
        or not np.array_equal(cells.snap_status, matched.snap_status)
    ):
        raise ValueError("Scenario and grid disagree")
    for col in ("walk_s", "best_s", "transit_s"):
        if not np.array_equal(
            cells[col].astype("Int64").fillna(-1), matched[col].astype("Int64").fillna(-1)
        ):
            raise ValueError("Different scenario times")
    cells["nearest_wcc"] = matched.nearest_wcc
    cells["nearest_m"] = matched.nearest_m
    start = points.loc[origin]
    missing = cells.best_s.isna()
    detached = matched.node_idx.isna()
    other = (
        matched.nearest_wcc.ne(start.nearest_wcc).fillna(False)
        & ~detached
        & pd.notna(start.node_idx)
    )
    cells["walk_check"] = np.select(
        [cells.walk_s.notna(), detached, np.full(len(cells), pd.isna(start.node_idx)), other],
        ["within_window", "unsnapped", "origin_unsnapped", "different_wcc"],
        default="check",
    )
    if pd.notna(start.node_idx):
        # A single unrestricted directed search separates cutoffs from disconnected nodes.
        full = walking_times(points, origin, graph, np.inf)[cells.point_idx.to_numpy(dtype=int)]
        expected = np.where(full <= horizon, full, np.inf)
        if not np.array_equal(expected, cells.walk_s.to_numpy(dtype=float, na_value=np.inf)):
            raise ValueError("Walking labels disagree with unrestricted Dijkstra")
        check = cells.walk_check.eq("check")
        cells.loc[check, "walk_check"] = np.where(
            np.isfinite(full[check]), "over_horizon", "no_directed_path"
        )
        cells["full_walk_s"] = np.where(np.isfinite(full), full, np.nan)
    else:
        cells["full_walk_s"] = np.nan
    links, n = neighbours(cells, limit)
    cells["review"] = np.select(
        [missing, cells.point_idx.isin(pd.concat([links.point_a, links.point_b]))],
        ["unreached", "review_neighbour"],
        default="other",
    )
    return cells, links, n


def river_lines(pbf):
    reader = osmium.FileProcessor(str(pbf), osmium.osm.NODE | osmium.osm.WAY)
    stream = reader.with_locations("sparse_mem_array").with_filter(
        osmium.filter.KeyFilter("waterway")
    )
    ways = []
    for obj in stream:
        if not obj.is_way() or obj.tags.get("waterway") != "river":
            continue
        if not any(obj.tags.get(k) == "Wisła" for k in ("name", "name:pl")):
            continue
        coords = [(n.lon, n.lat) for n in obj.nodes]
        if len(coords) >= 2:
            ways.append(shapely.LineString(coords))
    if not ways:
        raise ValueError("No named Wisła river centreline found")
    return gpd.GeoSeries(ways, crs=4326).to_crs(2180).union_all()


def crossings(path, river):
    shapely.prepare(river)
    hits = []
    fields = ["way_id", "segment", "highway", "bridge", "tunnel", "geometry"]
    for batch in pq.ParquetFile(path).iter_batches(batch_size=50000, columns=fields):
        shapes = shapely.from_wkb(batch.column(fields.index("geometry")).to_pylist())
        mask = shapely.intersects(river, shapes)
        if mask.any():
            rows = batch.filter(mask).to_pandas().drop(columns="geometry")
            hits.append(gpd.GeoDataFrame(rows, geometry=shapes[mask], crs=2180))
    if not hits:
        return None
    frame = pd.concat(hits, ignore_index=True).drop_duplicates(["way_id", "segment"]).copy()
    tagged = ~frame[["bridge", "tunnel"]].fillna("").isin(["", "no", "false", "0"])
    frame["check"] = np.where(tagged.any(axis=1), "tagged", "inspect")
    return frame


def build(grid, out, limit, pbf, targets):
    meta, _, _, horizon = load(grid)
    scenario = Path(meta["scenario"])
    info = read(scenario)
    if any(
        info[k] != meta[k]
        for k in ("snapshot", "access_build", "date", "start", "deadline", "origin_idx")
    ):
        raise ValueError("Grid metadata mismatch")
    root = Path("data/processed")
    top = root / "topology" / info["topology_build"]
    graph = load_npz(top / "walk_seconds.npz")
    cells = gpd.read_parquet(grid / "cells.parquet")
    points = gpd.read_parquet(scenario / "demand.parquet").set_index("point_idx").sort_index()
    if len(cells) != len(points):
        raise ValueError("Demand count mismatch")
    if info["origin_idx"] not in points.index:
        pois = gpd.read_parquet(
            scenario / "poi.parquet",
            columns=["point_idx", "geometry", "node_idx", "connector_s", "nearest_wcc"],
        ).set_index("point_idx")
        points = pd.concat([points, pois]).sort_index()
    cells, links, n = audit(cells, points, info["origin_idx"], graph, horizon, limit)
    out.mkdir()
    package = out / "validation.gpkg"
    cells.to_file(package, layer="diagnostics", index=False)
    if len(links):
        links.to_file(package, layer="neighbours", index=False)
    links.drop(columns="geometry").sort_values("jump_s", ascending=False).to_csv(
        out / "pairs.csv", index=False
    )
    missing = cells.loc[cells.best_s.isna()]
    missing.groupby("walk_check").agg(
        cells=("grid_id", "size"), residents=("population", "sum")
    ).to_csv(out / "unreached.csv")
    report = {
        "grid": grid.name,
        "scenario": str(scenario),
        "attribution": info["attribution"],
        "jump_limit_s": limit,
        "pairs": n,
        "time_jumps": int(links.kind.eq("time_jump").sum()),
        "reach_edges": int(links.kind.eq("reach_edge").sum()),
        "unreached_cells": len(missing),
        "unreached_residents": int(missing.population.sum()),
        "river": "skipped",
        "journeys": [],
    }
    if pbf:
        walk = root / "walk" / info["walk_build"]
        if digest(pbf) != read(walk)["pbf_sha256"]:
            raise ValueError("PBF differs from the walking build")
        print("Checking walking edges against the Wisła centreline...", flush=True)
        river = river_lines(pbf)
        hits = crossings(walk / "edges.parquet", river)
        if hits is None:
            raise ValueError("No intersections found. Inspect PBF coverage and name tags.")
        hits.to_file(package, layer="river_edges", index=False)
        report["river"] = {
            "segments": len(hits),
            "inspect": int(hits.check.eq("inspect").sum()),
        }
    for target in dict.fromkeys(targets):
        trip = reconstruct(
            scenario, out / f"journey_{target}", load_settings(Path.cwd())[1], target
        )
        report["journeys"].append(
            {k: trip[k] for k in ("target_idx", "arrival", "mode", "duration_s", "transfers")}
        )
    (out / "summary.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--grid", type=Path, required=True)
    parser.add_argument("--jump-s", type=int, default=600)
    parser.add_argument("--pbf", type=Path)
    parser.add_argument("--targets", type=int, nargs="+", default=[])
    args = parser.parse_args()
    parent = Path("data/reports/accessibility/validation")
    parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=parent) as tmp:
        out = Path(tmp) / "result"
        report = build(args.grid, out, args.jump_s, args.pbf, args.targets)
        saved = out.rename(parent / datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ"))
    print(json.dumps(report, indent=2))
    print("Saved", saved)


if __name__ == "__main__":
    main()
