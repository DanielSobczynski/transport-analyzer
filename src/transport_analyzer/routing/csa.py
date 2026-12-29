"""Basic chronological connection scan and a relaxed GTFS diagnostic."""

import argparse
import json
from collections import defaultdict, deque
from itertools import groupby
from math import inf
from pathlib import Path
from time import perf_counter

import numpy as np
import pyarrow.parquet as pq

from transport_analyzer.gtfs.time import service_seconds
from transport_analyzer.routing.lesson import ACCESS, EGRESS, RIDES, clock, enumerate_journeys


def scan(connections, initial, minimum=0, deadline=inf, trace=None):
    """Scan (departure, arrival, origin, target) rows treating each as a new ride."""
    if minimum < 0:
        raise ValueError("Negative change time")
    arrival = {s: t for s, t in initial.items() if t <= deadline}
    ready = arrival.copy()
    previous = -inf
    for dep, group in groupby(connections, key=lambda row: row[0]):
        if dep < previous:
            raise ValueError("Departures must be sorted")
        previous = dep
        # A zero-duration arrival can unlock earlier rows of this same departure batch.
        waiting = defaultdict(list)
        for _, arr, u, v in group:
            if arr < dep:
                raise ValueError("Arrival precedes departure")
            if arr <= deadline:
                waiting[u].append((v, arr))
        queue = deque(u for u in waiting if ready.get(u, inf) <= dep)
        while queue:
            u = queue.popleft()
            for v, arr in waiting.pop(u, []):
                if arr >= arrival.get(v, inf):
                    continue
                arrival[v] = arr
                old = ready.get(v, inf)
                ready[v] = min(old, arr + minimum)
                if old > dep >= ready[v] and v in waiting:
                    queue.append(v)
        if trace is not None:
            trace(dep, arrival.copy(), ready.copy())
    return arrival


def demo(start, minimum):
    def show(dep, arrival, ready):
        values = [
            clock(labels[key]) if key in labels else "-"
            for labels, key in [(arrival, "C"), (ready, "C"), (arrival, "D")]
        ]
        print(clock(dep), *(f"{v:>10}" for v in values))

    print("Depart     C arrive    C ready   D arrive")
    rows = [(r.dep, r.arr, r.origin, r.target) for r in RIDES]
    initial = {k: start + cost for k, cost in ACCESS.items()}
    labels = scan(rows, initial, minimum, trace=show)
    best = labels.get("D", inf) + EGRESS
    expected = enumerate_journeys(start, minimum)
    if best != (expected[0][0] if expected else inf):
        raise RuntimeError("Reference disagreement")
    print("Door arrival", clock(best) if best != inf else "unreachable")
    print("Reference match", True)


def diagnostic(window, origin):
    # Sprint 1.6 directory layout identifies the matching physical stop keys.
    build = window.parent.name
    snapshot = window.parents[2].name
    path = Path("data/processed") / snapshot / build / "physical_stops.parquet"
    stops = pq.read_table(path, columns=["physical_key", "stop_name", "stop_code"]).to_pylist()
    names = {r["physical_key"]: r for r in stops}
    keys = [k for k, r in names.items() if r["stop_code"] == origin]
    if len(keys) != 1:
        raise ValueError("Choose a stop code with exactly one physical key")
    meta = json.loads((window / "summary.json").read_text(encoding="utf-8"))
    data = np.load(window / "window.npy", allow_pickle=False)
    start, end = meta["start_s"], meta["end_s"]
    if len(data) != meta["window_legs"] or np.any(
        (data["dep_s"] < start) | (data["dep_s"] >= end)
    ):
        raise ValueError("Invalid departure window")
    if (set(data["from_stop"]) | set(data["to_stop"])) - names.keys():
        raise ValueError("Unknown GTFS stop key")
    rows = zip(
        *(data[k].tolist() for k in ("dep_s", "arr_s", "from_stop", "to_stop")), strict=True
    )
    tic = perf_counter()
    labels = scan(rows, {keys[0]: start}, deadline=end)
    elapsed = perf_counter() - tic
    ordered = sorted(labels, key=lambda k: (labels[k], k))
    return {
        "model": "relaxed_scan_zero_change_no_boarding_rules_no_footpaths",
        "snapshot": snapshot,
        "build": build,
        "date": meta["service_date"],
        "start": clock(start),
        "deadline": clock(end),
        "origin": names[keys[0]],
        "legs": len(data),
        "reached_including_origin": len(labels),
        "first_labels": [{**names[k], "arrival": clock(labels[k])} for k in ordered[:8]],
        "scan_ms": round(elapsed * 1000, 3),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--window", type=Path)
    parser.add_argument("--origin")
    parser.add_argument("--start", type=service_seconds)
    parser.add_argument("--minimum", type=int)
    args = parser.parse_args()
    if args.window:
        if not args.origin or args.start is not None or args.minimum is not None:
            parser.error("Use --window with --origin only")
        print(json.dumps(diagnostic(args.window, args.origin), indent=2, ensure_ascii=False))
    else:
        if args.origin or (args.minimum is not None and args.minimum < 0):
            parser.error("Use a nonnegative minimum and no origin for the exercise")
        demo(
            args.start if args.start is not None else service_seconds("07:30:00"),
            args.minimum if args.minimum is not None else 120,
        )


if __name__ == "__main__":
    main()
