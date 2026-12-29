"""Reconstruct a timetable itinerary from a saved Sprint 3.5 scenario."""

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd

from transport_analyzer.gtfs.time import service_seconds
from transport_analyzer.network.transfers import read
from transport_analyzer.routing.footpaths import load_paths
from transport_analyzer.routing.lesson import clock
from transport_analyzer.routing.multimodal import load_links
from transport_analyzer.routing.trips import load_window, trip_scan
from transport_analyzer.settings import load_settings


def legs(prefix, origin, destination, start, finish):
    """Unwind immutable boarding and alighting records, then partition elapsed time."""
    rides = []
    while prefix is not None:
        boarding, target, end = prefix
        (prefix, at), source, dep, trip = boarding
        rides.append((source, at, dep, trip, target, end))
    result = []
    cursor = start
    place = origin

    def add(kind, target, end, trip=None):
        nonlocal cursor, place
        if end < cursor:
            raise ValueError("Non-monotone journey")
        result.append(
            {
                "kind": kind,
                "from": place,
                "to": target,
                "start": clock(cursor),
                "end": clock(end),
                "seconds": end - cursor,
                "instance": trip,
            }
        )
        cursor, place = end, target

    for source, at, dep, trip, target, end in reversed(rides):
        if not result:
            add("access", source, at)
        elif place != source:
            add("transfer_walk", source, at)
        if dep > cursor:
            add("wait", source, dep)
        add("ride", target, end, trip)
    add("egress" if rides else "walk", destination, finish)
    return result


def metadata(window, base):
    w = pd.read_parquet(
        window / "window.parquet",
        columns=["instance_index", "trip_key", "route_key", "service_date"],
    ).drop_duplicates()
    trips = pd.read_parquet(
        base / "trips.parquet", columns=["trip_key", "trip_uid", "trip_headsign"]
    )
    routes = pd.read_parquet(
        base / "routes.parquet", columns=["route_key", "route_short_name", "route_type"]
    )
    joined = w.merge(trips, on="trip_key", validate="many_to_one").merge(
        routes, on="route_key", validate="many_to_one"
    )
    return joined.set_index("instance_index", verify_integrity=True).to_dict("index")


def reconstruct(scenario, out, routing, target=None):
    info = read(scenario)
    root = Path("data/processed")
    access = root / "access" / info["access_build"]
    am = read(access)
    transfer = root / "transfers" / info["transfer_build"]
    tm = read(transfer)
    window = (
        Path("data/reports")
        / info["snapshot"]
        / "connections"
        / info["gtfs_build"]
        / info["window"]
    )
    snapshot, version, names, meta, rows, _ = load_window(window)
    if (
        any(
            info[k] != am[k] or info[k] != tm[k]
            for k in (
                "snapshot",
                "gtfs_build",
                "topology_build",
                "walk_build",
                "snap_build",
                "walking_speed_kmh",
            )
        )
        or info["transfer_build"] != am["transfer_build"]
        or info["date"] != meta["service_date"]
    ):
        raise ValueError("Scenario and builds disagree")
    paths = load_paths(transfer, snapshot, version, len(names), routing)
    start, deadline = map(service_seconds, (info["start"], info["deadline"]))
    n = am["points"]
    origin = info["origin_idx"]
    ptr, idx, cost = load_links(
        access / "access.npz", n, 1, len(names) + 1, am["access"]["links"]
    )
    initial = {int(idx[i]): start + int(cost[i]) for i in range(ptr[origin], ptr[origin + 1])}
    trace = {}
    alight, _ = trip_scan(
        rows,
        initial,
        info["minimum_s"],
        deadline,
        info["policy"],
        footpaths=paths,
        alighting_only=True,
        trace=trace,
    )
    ptr, idx, cost = load_links(
        access / "egress.npz", len(names) + 1, 0, n, am["egress"]["links"]
    )
    best = np.full(n, np.inf)
    via = np.full(n, -1, dtype=int)
    for k in sorted(alight):
        sl = slice(ptr[k], ptr[k + 1])
        candidate = alight[k] - start + cost[sl].astype(np.int64)
        improve = (candidate < best[idx[sl]]) & (candidate <= deadline - start)
        ids = idx[sl][improve]
        best[ids] = candidate[improve]
        via[ids] = k
    columns = ["point_idx", "transit_s", "best_s", "best_mode"]
    points = (
        pd.concat(
            [
                pd.read_parquet(scenario / f"{key}.parquet", columns=columns)
                for key in ("demand", "poi")
            ]
        )
        .set_index("point_idx", verify_integrity=True)
        .sort_index()
    )
    if not np.array_equal(points.index, np.arange(n)) or not np.array_equal(
        best, points.transit_s.to_numpy(dtype=float, na_value=np.inf)
    ):
        raise ValueError("Replayed transit times differ from Sprint 3.5")
    if target is None:
        # Prefer an early example with a genuine inter-platform walk.
        choices = points.loc[points.best_mode == "transit"].sort_values(["best_s", "point_idx"])
        if choices.empty:
            raise ValueError("No transit winners. Supply --target for a walking journey.")
        target = int(choices.index[0])
        for i in choices.index:
            if any(
                x["kind"] == "transfer_walk"
                for x in legs(
                    trace[via[i]], "origin", "destination", start, start + int(best[i])
                )
            ):
                target = int(i)
                break
    if target not in points.index or pd.isna(points.at[target, "best_s"]):
        raise ValueError("Destination unknown or unreachable in the saved scenario")
    duration = int(points.at[target, "best_s"])
    mode = points.at[target, "best_mode"]
    prefix = trace[via[target]] if mode == "transit" else None
    steps = legs(prefix, f"point {origin}", f"point {target}", start, start + duration)
    routes = metadata(window, root / snapshot / version)
    for step in steps:
        for field in ("from", "to"):
            key = step[field]
            if key in names:
                stop = names[key]
                step[field + "_key"] = key
                step[field] = f"{stop['stop_name']} {stop['stop_code']}"
        if step["kind"] == "ride":
            row = routes[step["instance"]]
            step.update(
                line=str(row["route_short_name"]),
                route_type=str(row["route_type"]),
                trip_uid=str(row["trip_uid"]),
                headsign=str(row["trip_headsign"]),
                service_date=str(row["service_date"]),
            )
    totals = {
        k: sum(s["seconds"] for s in steps if s["kind"] == k)
        for k in ("access", "wait", "ride", "transfer_walk", "egress", "walk")
    }
    if sum(totals.values()) != duration or (mode == "transit" and duration != best[target]):
        raise ValueError("Elapsed time mismatch")
    report = {
        "scenario": scenario.name,
        "date": info["date"],
        "origin_idx": origin,
        "target_idx": target,
        "mode": mode,
        "departure": info["start"],
        "arrival": clock(start + duration),
        "duration_s": duration,
        "transfers": max(0, sum(s["kind"] == "ride" for s in steps) - 1),
        "breakdown_s": totals,
        "verified_transit_labels": n,
        "steps": steps,
    }
    out.mkdir()
    (out / "journey.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    pd.DataFrame(steps).to_csv(out / "steps.csv", index=False, encoding="utf-8-sig")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", type=Path, required=True)
    parser.add_argument("--target", type=int)
    args = parser.parse_args()
    parent = Path("data/reports/routing/journeys")
    parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=parent) as tmp:
        out = Path(tmp) / "journey"
        report = reconstruct(args.scenario, out, load_settings(Path.cwd())[1], args.target)
        saved = out.rename(parent / datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ"))
    print(json.dumps(report, indent=2, ensure_ascii=False))
    print("Saved", saved)


if __name__ == "__main__":
    main()
