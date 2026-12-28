"""Snap points to pedestrian nodes and expose alternative main-component candidates."""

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
import shapely
from scipy.spatial import cKDTree

from transport_analyzer.settings import load_settings


class Index:
    def __init__(self, path):
        columns = ["node_idx", "node_id", "x", "y", "main_wcc", "wcc"]
        nodes = pq.read_table(path, columns=columns).to_pandas()
        if nodes.isna().any().any() or not np.array_equal(
            nodes.node_idx, np.arange(len(nodes))
        ):
            raise ValueError("Invalid CSR node mapping")
        self.ids = nodes.node_id.to_numpy()
        if (self.ids[1:] <= self.ids[:-1]).any():
            raise ValueError("Expected strictly increasing OSM IDs")
        self.xy = nodes[["x", "y"]].to_numpy(dtype=float)
        self.wcc = nodes.wcc.to_numpy()
        self.main = nodes.main_wcc.to_numpy(dtype=bool)
        self.rows = np.flatnonzero(self.main)
        if not len(self.rows):
            raise ValueError("Missing largest weak component")
        self.tree = cKDTree(self.xy)
        self.primary = cKDTree(self.xy[self.rows])

    @staticmethod
    def nearest(tree, points):
        # Resolve exact ties by lowest OSM ID (input sorted by ID).
        d, i = tree.query(points, k=2)
        for row in np.flatnonzero(d[:, 0] == d[:, 1]):
            ties = tree.query_ball_point(points[row], np.nextafter(d[row, 0], np.inf))
            i[row, 0] = min(ties)
        return d[:, 0], i[:, 0]

    def match(self, frame, limit, speed):
        if not np.isfinite([limit, speed]).all() or limit <= 0 or speed <= 0:
            raise ValueError("Expected positive distance limit and walking speed")
        if frame.crs is None or not frame.geom_type.eq("Point").all() or frame.is_empty.any():
            raise ValueError("Expected points with a CRS")
        result = frame.to_crs(2180).reset_index(drop=True)
        points = np.column_stack([result.geometry.x, result.geometry.y])
        if "physical_key" in result:
            projected = result[["x_m", "y_m"]].to_numpy()
            if not np.allclose(points, projected, atol=0.1, rtol=0):
                raise ValueError("GTFS geometry disagrees with projected coordinates")
            points = projected
        d, i = self.nearest(self.tree, points)
        local = ~self.main[i]
        alt = i.copy()
        main_d = d.copy()
        if local.any():
            distances, indices = self.nearest(self.primary, points[local])
            alt[local] = self.rows[indices]
            main_d[local] = distances
        ok = d <= limit
        result["nearest_id"] = self.ids[i]
        result["nearest_m"] = d
        result["nearest_main_wcc"] = ~local
        result["nearest_wcc"] = self.wcc[i]
        result["main_wcc_m"] = main_d
        result["main_node_id"] = self.ids[alt]
        result["main_extra_m"] = np.maximum(main_d - d, 0)
        result["snap_status"] = np.select([~ok, local], ["too_far", "local"], default="main")
        result["node_idx"] = pd.Series(i, dtype="Int32").where(ok)
        result["node_id"] = pd.Series(self.ids[i], dtype="Int64").where(ok)
        result["connector_m"] = np.where(ok, d, np.nan)
        result["connector_s"] = result.connector_m * 3.6 / speed
        result["review"] = local | ~ok | (d > 50)
        return result, self.xy[i], self.xy[alt]


def metrics(frame, limit):
    ok = frame.node_idx.notna()
    stats = {
        "total": len(frame),
        "matched": int(ok.sum()),
        "too_far": int((~ok).sum()),
        "matched_local": int((frame.snap_status == "local").sum()),
        "main_within_limit": int((frame.main_wcc_m <= limit).sum()),
        "review": int(frame.review.sum()),
        "p95_nearest_m": round(float(frame.nearest_m.quantile(0.95)), 2)
        if len(frame)
        else None,
    }
    if "population" in frame:
        total = int(frame.population.sum())
        matched = int(frame.loc[ok, "population"].sum())
        stats.update(
            residents=total,
            matched_residents=matched,
            unmatched_residents=total - matched,
            matched_pct=round(100 * matched / total, 3) if total else None,
            local_residents=int(frame.loc[frame.snap_status == "local", "population"].sum()),
        )
    return stats


def review_lines(frame, nearest, main, out):
    start = np.column_stack([frame.geometry.x, frame.geometry.y])
    parts = []
    for label, ends in [("nearest", nearest), ("main", main)]:
        mask = frame.review.to_numpy() & np.any(start != ends, axis=1)
        if label == "main":
            mask &= ~frame.nearest_main_wcc.to_numpy()
        part = frame.loc[
            mask, ["physical_key", "stop_code", "stop_name", "has_calls", "snap_status"]
        ].copy()
        part["candidate"] = label
        part["distance_m"] = np.linalg.norm(start[mask] - ends[mask], axis=1)
        lines = shapely.linestrings(np.stack([start[mask], ends[mask]], axis=1))
        parts.append(gpd.GeoDataFrame(part, geometry=lines, crs=2180))
    pd.concat(parts, ignore_index=True).to_parquet(out, index=False)


def build(topology, demand, poi, out, speed, limits):
    tic = perf_counter()
    meta = json.loads((topology / "summary.json").read_text(encoding="utf-8"))
    index = Index(topology / "node_topology.parquet")
    if len(index.ids) != meta["nodes"]:
        raise ValueError("Topology node count mismatch")
    out.mkdir()
    report = {k: meta[k] for k in ("snapshot", "gtfs_build", "walk_build", "attribution")}
    report.update(topology_build=topology.name, walking_speed_kmh=speed, limits_m=limits)
    for name, key, path in [
        ("stops", "physical_key", topology / "stop_proximity.parquet"),
        ("demand", "demand_id", demand),
        ("poi", "poi_id", poi),
    ]:
        frame = gpd.read_parquet(path)
        if frame[key].isna().any() or not frame[key].is_unique:
            raise ValueError(f"Missing or duplicate {key}")
        result, near, main = index.match(frame, limits[name], speed)
        if name == "stops":
            # The deterministic tie rule may differ from the 2.3 nearest-node choice.
            result["nearest_wcc_size"] = np.bincount(index.wcc)[result.nearest_wcc]
            review_lines(result, near, main, out / "stop_review_lines.parquet")
            report["called_stops"] = metrics(result.loc[result.has_calls], limits[name])
        else:
            report["city_" + name] = metrics(result.loc[result.in_city], limits[name])
        report[name] = metrics(result, limits[name])
        result.to_parquet(out / (name + ".parquet"), index=False, compression="zstd")
    report["seconds"] = round(perf_counter() - tic, 2)
    (out / "summary.json").write_text(
        json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--topology", required=True, type=Path)
    for name, default in [("stops", 100), ("demand", 150), ("poi", 100)]:
        parser.add_argument(f"--{name}-m", type=float, default=default)
    args = parser.parse_args()
    area, routing = load_settings(Path.cwd())
    demand = Path(area.population).with_name("demand_points.parquet")
    poi = Path(area.poi)
    if not demand.is_file() or not poi.is_file():
        parser.error("Run python -m transport_analyzer.spatial.georoute first")
    meta = json.loads((args.topology / "summary.json").read_text(encoding="utf-8"))
    walk = Path("data/processed/walk") / meta["walk_build"] / "summary.json"
    if (
        json.loads(walk.read_text(encoding="utf-8"))["walking_speed_kmh"]
        != routing.walking_speed_kmh
    ):
        parser.error("Walking speed differs from the walk build")
    parent = Path("data/processed/snapping")
    parent.mkdir(parents=True, exist_ok=True)
    limits = {"stops": args.stops_m, "demand": args.demand_m, "poi": args.poi_m}
    with TemporaryDirectory(dir=parent) as tmp:
        out = Path(tmp) / "result"
        report = build(args.topology, demand, poi, out, routing.walking_speed_kmh, limits)
        print(json.dumps(report, indent=2))
        print("Saved", out.rename(parent / datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")))


if __name__ == "__main__":
    main()
