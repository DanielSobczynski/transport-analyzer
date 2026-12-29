"""One-to-all travel times from a prepared point, with separate walking and transit results."""

import argparse
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import geopandas as gpd
import numpy as np
import pandas as pd
from scipy.sparse import load_npz
from scipy.sparse.csgraph import dijkstra

from transport_analyzer.network.transfers import read
from transport_analyzer.routing.footpaths import load_paths
from transport_analyzer.routing.lesson import clock
from transport_analyzer.routing.trips import POLICIES, load_window, trip_scan
from transport_analyzer.settings import load_settings


def load_links(path, size, low, high, count):
    with np.load(path, allow_pickle=False) as data:
        ptr, idx, cost = (data[k] for k in ("indptr", "indices", "walk_s"))
    if any(x.ndim != 1 or x.dtype.kind != "i" for x in (ptr, idx, cost)) or (
        len(ptr) != size + 1
        or ptr[0] != 0
        or np.any(np.diff(ptr) < 0)
        or not (ptr[-1] == len(idx) == len(cost) == count)
        or np.any(cost < 0)
        or np.any((idx < low) | (idx >= high))
    ):
        raise ValueError(f"Invalid links in {path}")
    return ptr, idx, cost


def origin_point(demand, stops, near):
    platform = stops.loc[stops.stop_code == near]
    if len(platform) != 1:
        raise ValueError("Choose a unique called stop code")
    cells = demand.loc[demand.population > 0]
    distance = cells.geometry.distance(platform.geometry.iloc[0])
    selected = cells.loc[distance == distance.min()].point_idx.min()
    return int(selected), round(float(distance.min()), 2)


def access_labels(origin, access, start, end):
    ptr, idx, cost = access
    first = slice(ptr[origin], ptr[origin + 1])
    return {
        int(k): start + int(t)
        for k, t in zip(idx[first], cost[first], strict=True)
        if start + int(t) <= end
    }


def egress_times(n, egress, alight, start, end):
    # Egress must start at a legal vehicle exit, never at an initial walking label.
    times = np.full(n, np.inf)
    ptr, idx, cost = egress
    for stop, arrival in alight.items():
        edges = slice(ptr[stop], ptr[stop + 1])
        np.minimum.at(times, idx[edges], arrival - start + cost[edges].astype(np.int64))
    times[times > end - start] = np.inf
    return times


def transit_times(origin, access, egress, rows, paths, start, end, minimum, policy):
    initial = access_labels(origin, access, start, end)
    alight, trips = trip_scan(
        rows, initial, minimum, end, policy, footpaths=paths, alighting_only=True
    )
    times = egress_times(len(access[0]) - 1, egress, alight, start, end)
    return times, initial, alight, len(trips)


def walking_times(points, origin, graph, horizon):
    result = np.full(len(points), np.inf)
    row = points.loc[origin]
    if pd.notna(row.node_idx):
        first = float(row.connector_s)
        distances = dijkstra(
            graph, directed=True, indices=int(row.node_idx), limit=horizon + 1e-7
        )
        valid = points.loc[points.node_idx.notna()]
        total = (
            first + distances[valid.node_idx.to_numpy(dtype=int)] + valid.connector_s.to_numpy()
        )
        result[valid.index] = np.ceil(np.round(total, 9))
        result[result > horizon] = np.inf
    result[origin] = 0
    return result


def summarize(frames, values, minutes):
    result = {}
    for m in minutes:
        cells, poi = frames["demand"], frames["poi"]
        c = cells.loc[values[cells.point_idx] <= 60 * m]
        p = poi.loc[values[poi.point_idx] <= 60 * m]
        result[str(m)] = {
            "residents": int(c.population.sum()),
            "city_residents": int(c.loc[c.in_city, "population"].sum()),
            "poi": len(p),
            "city_poi": int(p.in_city.sum()),
        }
    return result


@dataclass
class RoutingData:
    names: dict
    meta: dict
    rows: list
    manifest: dict
    paths: dict
    frames: dict
    points: gpd.GeoDataFrame
    access: tuple
    egress: tuple
    graph: object


def load_data(root, window, access, routing):
    snapshot, version, names, meta, rows, _ = load_window(window)
    am = read(access)
    transfer = root / "transfers" / am["transfer_build"]
    tm = read(transfer)
    top = root / "topology" / am["topology_build"]
    topo = read(top)
    if (
        any(
            am[k] != tm[k]
            for k in (
                "snapshot",
                "gtfs_build",
                "snap_build",
                "topology_build",
                "walk_build",
                "walking_speed_kmh",
            )
        )
        or any(am[k] != topo[k] for k in ("snapshot", "gtfs_build", "walk_build"))
        or am["access"]["limit_m"] != routing.max_access_m
        or am["egress"]["limit_m"] != routing.max_egress_m
    ):
        raise ValueError("Incompatible spatial builds or walking limits")
    paths = load_paths(transfer, snapshot, version, len(names), routing)
    frames = {k: gpd.read_parquet(access / f"{k}.parquet") for k in ("demand", "poi")}
    points = (
        pd.concat(
            [f[["point_idx", "node_idx", "connector_s", "geometry"]] for f in frames.values()]
        )
        .set_index("point_idx")
        .sort_index()
    )
    n = len(points)
    if n != am["points"] or not np.array_equal(points.index, np.arange(n)):
        raise ValueError("Invalid point mapping")
    a = load_links(access / "access.npz", n, 1, len(names) + 1, am["access"]["links"])
    e = load_links(access / "egress.npz", len(names) + 1, 0, n, am["egress"]["links"])
    graph = load_npz(top / "walk_seconds.npz")
    if graph.shape != (topo["nodes"], topo["nodes"]) or graph.nnz != topo["unique_arcs"]:
        raise ValueError("Invalid walking graph")
    return RoutingData(names, meta, rows, am, paths, frames, points, a, e, graph)


def build(
    root,
    window,
    access,
    out,
    routing,
    near=None,
    point=None,
    policy="driver",
    *,
    departure=None,
    horizon=None,
):
    tic = perf_counter()
    data = load_data(root, window, access, routing)
    meta, am, names = data.meta, data.manifest, data.names
    frames, points = data.frames, data.points
    transfer = root / "transfers" / am["transfer_build"]
    start = meta["start_s"] if departure is None else departure
    end = min(meta["end_s"], start + 60 * routing.max_journey_min)
    if not meta["start_s"] <= start < meta["end_s"]:
        raise ValueError("Departure outside the GTFS window")
    if horizon is not None:
        if horizon <= 0 or start + 60 * horizon > end:
            raise ValueError("Incomplete comparison horizon")
        end = start + 60 * horizon
    offset = None
    if near is not None:
        point, offset = origin_point(
            frames["demand"], gpd.read_parquet(transfer / "transfer_stops.parquet"), near
        )
    if point not in points.index:
        raise ValueError("Unknown point_idx")
    transit, initial, alight, trips = transit_times(
        point,
        data.access,
        data.egress,
        data.rows,
        data.paths,
        start,
        end,
        routing.min_transfer_s,
        policy,
    )
    walk = walking_times(points, point, data.graph, end - start)
    best = np.minimum(walk, transit)
    mode = np.select(
        [~np.isfinite(best), walk <= transit], ["unreached", "walk"], default="transit"
    )
    out.mkdir()
    for name, f in frames.items():
        ids = f.point_idx.to_numpy()
        for field, values in [("walk_s", walk), ("transit_s", transit), ("best_s", best)]:
            f[field] = pd.array(
                np.where(np.isfinite(values[ids]), values[ids], np.nan), dtype="Int32"
            )
        f["best_mode"] = mode[ids]
        f["is_origin"] = ids == point
        f.to_parquet(out / f"{name}.parquet", index=False)
    initial_rows = [
        {**names[k], "access_s": t - start, "ready": clock(t)}
        for k, t in sorted(initial.items(), key=lambda item: item[1])
    ]
    pd.DataFrame(
        initial_rows, columns=["physical_key", "stop_name", "stop_code", "access_s", "ready"]
    ).to_csv(out / "initial_stops.csv", index=False, encoding="utf-8-sig")
    minutes = [m for m in routing.thresholds_min if m * 60 <= end - start]
    geometry = points.loc[point].geometry
    report = {
        k: am[k]
        for k in (
            "snapshot",
            "gtfs_build",
            "walk_build",
            "topology_build",
            "snap_build",
            "transfer_build",
            "walking_speed_kmh",
            "attribution",
        )
    }
    report.update(
        created_utc=datetime.now(UTC).isoformat(),
        access_build=access.name,
        window=window.name,
        date=meta["service_date"],
        start=clock(start),
        deadline=clock(end),
        policy=policy,
        minimum_s=routing.min_transfer_s,
        access_m=routing.max_access_m,
        egress_m=routing.max_egress_m,
        transfer_m=routing.max_transfer_walk_m,
        origin_idx=point,
        near=near,
        offset_m=offset,
        origin_xy_2180=[geometry.x, geometry.y],
        initial_stops=len(initial),
        alighting_keys=len(alight),
        reachable_instances=trips,
        walk_only=summarize(frames, walk, minutes),
        via_transit=summarize(frames, transit, minutes),
        combined=summarize(frames, best, minutes),
        seconds=round(perf_counter() - tic, 3),
    )
    (out / "summary.json").write_text(
        json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--window", required=True, type=Path)
    parser.add_argument("--access", required=True, type=Path)
    parser.add_argument("--policy", choices=POLICIES, default="driver")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--near")
    group.add_argument("--point", type=int)
    args = parser.parse_args()
    _, routing = load_settings(Path.cwd())
    parent = Path("data/reports/routing/multimodal")
    parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=parent) as tmp:
        out = Path(tmp) / "result"
        report = build(
            Path("data/processed"),
            args.window,
            args.access,
            out,
            routing,
            args.near,
            args.point,
            args.policy,
        )
        saved = out.rename(parent / datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ"))
        print(json.dumps(report, indent=2))
        print("Saved", saved)


if __name__ == "__main__":
    main()
