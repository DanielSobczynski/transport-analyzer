"""Compare same-stop transfers with directed inter-stop walking transfers."""

import argparse
import json
from math import inf
from pathlib import Path
from time import perf_counter

import numpy as np

from transport_analyzer.routing.lesson import clock
from transport_analyzer.routing.trips import POLICIES, load_window, trip_scan
from transport_analyzer.settings import load_settings


def load_paths(folder, snapshot, build, n, routing):
    meta = json.loads((folder / "summary.json").read_text(encoding="utf-8"))
    if (meta["snapshot"], meta["gtfs_build"]) != (snapshot, build):
        raise ValueError("GTFS snapshot or build mismatch")
    if (
        meta["walking_speed_kmh"] != routing.walking_speed_kmh
        or meta["limit_m"] != routing.max_transfer_walk_m
    ):
        raise ValueError("Speed or walking limit changed. Rebuild transfers.")
    with np.load(folder / "transfers.npz", allow_pickle=False) as arrays:
        ptr, dest, walk, cost = (
            arrays[k] for k in ("indptr", "to_stop", "walk_s", "transfer_s")
        )
    if any(a.ndim != 1 or a.dtype.kind != "i" for a in (ptr, dest, walk, cost)):
        raise ValueError("Expected signed integer vectors")
    if (
        len(ptr) != n + 2
        or ptr[0] != 0
        or ptr[1] != 0
        or np.any(np.diff(ptr) < 0)
        or not (ptr[-1] == len(dest) == len(walk) == len(cost) == meta["directed_transfers"])
        or np.any((dest < 1) | (dest > n))
        or np.any(walk < 0)
        or np.any(walk > routing.walk_seconds(meta["limit_m"]))
        or not np.array_equal(cost, np.maximum(walk, meta["min_transfer_s"]))
    ):
        raise ValueError("Invalid transfer arrays")
    edges = list(zip(dest.tolist(), walk.tolist(), strict=True))
    return {k: edges[ptr[k] : ptr[k + 1]] for k in range(1, n + 1) if ptr[k] < ptr[k + 1]}


def compare(window, transfers, origin, minimum, policy, routing):
    snapshot, build, names, meta, rows, initial = load_window(window, origin)
    paths = load_paths(transfers, snapshot, build, len(names), routing)
    deadline = meta["end_s"]
    baseline, base_trips = trip_scan(rows, initial, minimum, deadline, policy)
    tic = perf_counter()
    labels, trips = trip_scan(rows, initial, minimum, deadline, policy, footpaths=paths)
    elapsed = perf_counter() - tic
    if not base_trips <= trips or any(labels.get(k, inf) > t for k, t in baseline.items()):
        raise RuntimeError("Adding footpaths worsened a baseline result")
    new = labels.keys() - baseline.keys()
    earlier = [k for k in baseline if labels[k] < baseline[k]]
    best = sorted(earlier, key=lambda k: (labels[k] - baseline[k], k))[:5]
    return {
        "model": "one_walk_between_rides",
        "origin": names[next(iter(initial))],
        "snapshot": snapshot,
        "build": build,
        "transfer_build": transfers.name,
        "date": meta["service_date"],
        "start": clock(meta["start_s"]),
        "deadline": clock(deadline),
        "policy": policy,
        "minimum_s": minimum,
        "transfer_arcs": sum(map(len, paths.values())),
        "same_stop_only": len(baseline),
        "reached_including_origin": len(labels),
        "new_stops": len(new),
        "earlier_stops": len(earlier),
        "reachable_instances": len(trips),
        "additional_instances": len(trips - base_trips),
        "largest_gains": [
            {
                **names[k],
                "before": clock(baseline[k]),
                "after": clock(labels[k]),
                "saved_s": baseline[k] - labels[k],
            }
            for k in best
        ],
        "scan_ms": round(elapsed * 1000, 3),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--window", required=True, type=Path)
    parser.add_argument("--transfers", required=True, type=Path)
    parser.add_argument("--origin", required=True)
    parser.add_argument("--policy", choices=POLICIES, default="driver")
    parser.add_argument("--minimum", type=int)
    args = parser.parse_args()
    _, routing = load_settings(Path.cwd())
    minimum = routing.min_transfer_s if args.minimum is None else args.minimum
    if minimum < 0:
        parser.error("Use a nonnegative minimum")
    print(
        json.dumps(
            compare(args.window, args.transfers, args.origin, minimum, args.policy, routing),
            indent=2,
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
