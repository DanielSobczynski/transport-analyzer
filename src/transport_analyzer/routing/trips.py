"""Trip-aware CSA with same-stop changes and explicit boarding policies."""

import argparse
import json
from collections import defaultdict, deque
from itertools import groupby
from math import inf
from pathlib import Path
from time import perf_counter

import numpy as np
import pyarrow.parquet as pq

from transport_analyzer.routing.csa import scan
from transport_analyzer.routing.lesson import clock
from transport_analyzer.settings import load_settings

FIELDS = ("dep_s", "arr_s", "from_stop", "to_stop", "instance_index", "pickup", "dropoff")
POLICIES = {"regular": {0}, "driver": {0, 3}}


def trip_scan(
    rows,
    initial,
    minimum=120,
    deadline=inf,
    policy="driver",
    *,
    footpaths=None,
    alighting_only=False,
    trace=None,
):
    """Read chronological legs with ties ordered by stop sequence within a trip."""
    if minimum < 0:
        raise ValueError("Negative transfer minimum")
    allowed = POLICIES[policy]
    arrival = {s: t for s, t in initial.items() if t <= deadline}
    ready = arrival.copy()
    # An initial walk may already reach a stop earlier than the first vehicle.
    # Only an actual alighting may trigger a transfer walk.
    alighted = {}
    onboard = set()
    if trace is not None:
        trace.clear()
        # Immutable prefixes keep old journeys valid when a label improves later.
        access_path = {s: (None, t) for s, t in ready.items()}
        boarded = {}
    last = {}
    previous = -inf
    for dep, group in groupby(rows, key=lambda r: r[0]):
        if dep < previous:
            raise ValueError("Unsorted departures")
        previous = dep
        if dep > deadline:
            break
        batch = list(group)
        waiting = defaultdict(list)
        following = {}
        through = {}
        tail = {}
        queue = deque()
        for index, (_, end, u, v, trip, pick, drop) in enumerate(batch):
            if end < dep or pick not in range(4) or drop not in range(4):
                raise ValueError("Invalid leg")
            if trip in last and (last[trip][0] > dep or last[trip][1] != u):
                raise ValueError("Broken trip sequence")
            last[trip] = (end, v)
            if trip in tail:
                following[tail[trip]] = index
            elif trip in onboard:
                queue.append(index)
                if trace is not None:
                    through[index] = boarded[trip]
            tail[trip] = index
            if pick in allowed:
                if ready.get(u, inf) <= dep:
                    queue.append(index)
                else:
                    waiting[u].append(index)

        # Only move forward along a trip, even when several legs depart together.
        processed = set()
        while queue:
            i = queue.popleft()
            if i in processed:
                continue
            processed.add(i)
            _, end, u, v, trip, _, drop = batch[i]
            if trace is not None:
                boarding = through[i] if i in through else (access_path[u], u, dep, trip)
                if i in following:
                    through[following[i]] = boarding
                else:
                    boarded[trip] = boarding
            onboard.add(trip)
            if i in following:
                queue.append(following[i])
            if drop not in allowed or end > deadline or end >= alighted.get(v, inf):
                continue
            if trace is not None:
                trace[v] = (boarding, v, end)
                if end + minimum < ready.get(v, inf):
                    access_path[v] = (trace[v], end)
            alighted[v] = end
            arrival[v] = min(arrival.get(v, inf), end)
            ready[v] = min(ready.get(v, inf), end + minimum)
            if ready[v] <= dep:
                queue.extend(waiting.pop(v, []))
            if footpaths is not None:
                for target, walk_s in footpaths.get(v, ()):
                    # Walking changes readiness only. Never chain two transfer arcs.
                    at = end + max(minimum, walk_s)
                    if at < ready.get(target, inf) and at <= deadline:
                        if trace is not None:
                            access_path[target] = (trace[v], end + walk_s)
                        ready[target] = at
                        if at <= dep:
                            queue.extend(waiting.pop(target, []))
    return (alighted if alighting_only else arrival), onboard


def load_window(window, origin=None):
    snapshot = window.parents[2].name
    build = window.parent.name
    path = Path("data/processed") / snapshot / build / "physical_stops.parquet"
    stops = pq.read_table(path, columns=["physical_key", "stop_name", "stop_code"]).to_pylist()
    names = {r["physical_key"]: r for r in stops}
    keys = [key for key, r in names.items() if r["stop_code"] == origin]
    if origin is not None and len(keys) != 1:
        raise ValueError("Choose a stop code with a single physical key")
    meta = json.loads((window / "summary.json").read_text(encoding="utf-8"))
    data = np.load(window / "window.npy", allow_pickle=False)
    start, end = meta["start_s"], meta["end_s"]
    if (
        data.dtype.names != FIELDS
        or len(data) != meta["window_legs"]
        or np.any((data["dep_s"] < start) | (data["dep_s"] >= end))
    ):
        raise ValueError("Invalid Sprint 1.6 window")
    if (set(data["from_stop"]) | set(data["to_stop"])) - names.keys():
        raise ValueError("Unknown stop key")
    if not np.array_equal(
        np.unique(data["instance_index"]), np.arange(meta["window_instances"])
    ):
        raise ValueError("Invalid trip indices")
    rows = data.tolist()
    initial = {keys[0]: start} if origin is not None else {}
    return snapshot, build, names, meta, rows, initial


def run(window, origin, minimum, policy):
    snapshot, build, names, meta, rows, initial = load_window(window, origin)
    start, end = meta["start_s"], meta["end_s"]
    relaxed = scan((r[:4] for r in rows), initial, deadline=end)
    zero, _ = trip_scan(rows, initial, 0, end, policy)
    tic = perf_counter()
    labels, trips = trip_scan(rows, initial, minimum, end, policy)
    ms = (perf_counter() - tic) * 1000
    for before, after in [(relaxed, zero), (zero, labels)]:
        if any(before.get(k, inf) > t for k, t in after.items()):
            raise RuntimeError("Restricting boarding improved an arrival")
    ordered = sorted(labels, key=lambda k: (labels[k], k))
    return {
        "model": "trip_scan_same_stop_only",
        "snapshot": snapshot,
        "build": build,
        "date": meta["service_date"],
        "start": clock(start),
        "deadline": clock(end),
        "origin": names[next(iter(initial))],
        "policy": policy,
        "minimum_s": minimum,
        "legs": len(rows),
        "relaxed": len(relaxed),
        "rules_zero_change": len(zero),
        "reached_including_origin": len(labels),
        "reachable_instances": len(trips),
        "later_than_relaxed": sum(t > relaxed[k] for k, t in labels.items()),
        "first_labels": [{**names[k], "arrival": clock(labels[k])} for k in ordered[:8]],
        "scan_ms": round(ms, 3),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--window", required=True, type=Path)
    parser.add_argument("--origin", required=True)
    parser.add_argument("--policy", choices=POLICIES, default="driver")
    parser.add_argument("--minimum", type=int)
    args = parser.parse_args()
    minimum = (
        args.minimum
        if args.minimum is not None
        else load_settings(Path.cwd())[1].min_transfer_s
    )
    if minimum < 0:
        parser.error("Use a nonnegative minimum")
    print(
        json.dumps(
            run(args.window, args.origin, minimum, args.policy), indent=2, ensure_ascii=False
        )
    )


if __name__ == "__main__":
    main()
