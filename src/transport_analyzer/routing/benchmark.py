"""Measure repeated one-to-all queries and verify a saved reference scenario."""

import argparse
import json
import platform
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import geopandas as gpd
import numpy as np
import pandas as pd
import psutil
import scipy

from transport_analyzer.network.transfers import read
from transport_analyzer.routing.lesson import clock
from transport_analyzer.routing.multimodal import (
    access_labels,
    egress_times,
    load_data,
    origin_point,
    summarize,
    walking_times,
)
from transport_analyzer.routing.trips import trip_scan
from transport_analyzer.settings import load_settings

STAGES = ("access", "csa", "egress", "walking", "aggregation", "total")
FIELDS = ["walk_s", "transit_s", "best_s"]


def query(data, origin, routing, policy):
    start = data.meta["start_s"]
    end = min(data.meta["end_s"], start + 60 * routing.max_journey_min)
    minutes = [m for m in routing.thresholds_min if m * 60 <= end - start]
    if not minutes:
        raise ValueError("Window shorter than the first threshold")
    a = perf_counter()
    initial = access_labels(origin, data.access, start, end)
    b = perf_counter()
    alight, trips = trip_scan(
        data.rows,
        initial,
        routing.min_transfer_s,
        end,
        policy,
        footpaths=data.paths,
        alighting_only=True,
    )
    c = perf_counter()
    transit = egress_times(len(data.points), data.egress, alight, start, end)
    d = perf_counter()
    walk = walking_times(data.points, origin, data.graph, end - start)
    e = perf_counter()
    best = np.minimum(walk, transit)
    totals = {
        key: summarize(data.frames, values, minutes)
        for key, values in zip(
            ("walk_only", "via_transit", "combined"), (walk, transit, best), strict=True
        )
    }
    f = perf_counter()
    elapsed = [b - a, c - b, d - c, e - d, f - e, f - a]
    timings = {k: v * 1000 for k, v in zip(STAGES, elapsed, strict=True)}
    totals.update(
        initial_stops=len(initial), alighting_keys=len(alight), reachable_instances=len(trips)
    )
    return timings, np.column_stack((walk, transit, best)), totals


def validate(labels, totals, origin):
    if (
        labels[origin, 2] != 0
        or np.isnan(labels).any()
        or (labels < 0).any()
        or not np.array_equal(labels[:, 2], np.minimum(labels[:, 0], labels[:, 1]))
    ):
        raise ValueError("Invalid travel times")
    for mode in ("walk_only", "via_transit", "combined"):
        previous = {}
        for m in sorted(totals[mode], key=int):
            current = totals[mode][m]
            for key, value in current.items():
                if value < previous.get(key, 0) or value > totals["combined"][m][key]:
                    raise ValueError("Inconsistent accessibility counts")
            previous = current


def reference_labels(folder, points):
    frames = [
        gpd.read_parquet(folder / f"{k}.parquet", columns=["point_idx", "geometry", *FIELDS])
        for k in ("demand", "poi")
    ]
    saved = pd.concat(frames).set_index("point_idx").sort_index()
    if (
        not saved.index.equals(points.index)
        or saved.crs != points.crs
        or not saved.geometry.geom_equals_exact(points.geometry, tolerance=0.001).all()
    ):
        raise ValueError("Reference point mapping or geometry mismatch")
    return saved[FIELDS].to_numpy(dtype=float, na_value=np.inf)


def stats(samples):
    return {
        "median_ms": float(np.median(samples)),
        "p95_ms": float(np.percentile(samples, 95)),
        "std_ms": float(np.std(samples, ddof=1)),
    }


def measure(data, origins, routing, ref, expected, repeats):
    if repeats < 2:
        raise ValueError("At least two repeats required")
    process = psutil.Process()
    records, baseline, results = [], {}, {}
    for i in range(repeats + 1):
        for code, (origin, offset) in origins.items():
            timings, labels, totals = query(data, origin, routing, ref["policy"])
            rss = process.memory_info().rss / 2**20
            if i == 0:
                validate(labels, totals, origin)
                if origin == ref["origin_idx"] and (
                    not np.array_equal(labels, expected)
                    or any(totals[k] != ref[k] for k in totals)
                ):
                    raise ValueError("Reference labels or totals differ")
                baseline[code] = labels, totals
                results[code] = dict(origin_idx=origin, offset_m=offset, **totals)
            else:
                before, counts = baseline[code]
                if not np.array_equal(before, labels) or counts != totals:
                    raise RuntimeError(f"Non-repeatable results for {code}")
                records.append(dict(origin=code, iteration=i, rss_mib=rss, **timings))
    samples = pd.DataFrame(records)
    summary = pd.DataFrame(
        [
            dict(origin=code, stage=stage, **stats(group[stage]))
            for code, group in samples.groupby("origin", sort=False)
            for stage in STAGES
        ]
    )
    return samples, summary, results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", type=Path, required=True)
    parser.add_argument("--near", nargs="*", default=["833-01", "517-01"])
    parser.add_argument("--repeats", type=int, default=20)
    args = parser.parse_args()
    _, routing = load_settings(Path.cwd())
    ref = read(args.scenario)
    root = Path("data/processed")
    window = (
        Path("data/reports")
        / ref["snapshot"]
        / "connections"
        / ref["gtfs_build"]
        / ref["window"]
    )
    access = root / "access" / ref["access_build"]
    process = psutil.Process()
    rss_before = process.memory_info().rss / 2**20
    tic = perf_counter()
    data = load_data(root, window, access, routing)
    load_ms = 1000 * (perf_counter() - tic)
    rss_loaded = process.memory_info().rss / 2**20
    start = data.meta["start_s"]
    end = min(data.meta["end_s"], start + 60 * routing.max_journey_min)
    if (
        ref["start"] != clock(start)
        or ref["deadline"] != clock(end)
        or ref["minimum_s"] != routing.min_transfer_s
        or ref["date"] != data.meta["service_date"]
        or any(
            data.manifest[k] != ref[k]
            for k in (
                "transfer_build",
                "topology_build",
                "walk_build",
                "snap_build",
                "walking_speed_kmh",
            )
        )
    ):
        raise ValueError("Use the full-window multimodal scenario with matching settings")
    expected = reference_labels(args.scenario, data.points)
    origins = {ref["near"] or "reference": (ref["origin_idx"], ref["offset_m"])}
    stops = gpd.read_parquet(
        root / "transfers" / ref["transfer_build"] / "transfer_stops.parquet"
    )
    for code in args.near:
        origin, offset = origin_point(data.frames["demand"], stops, code)
        if origin in {value[0] for value in origins.values()} or code in origins:
            raise ValueError(f"Duplicate origin for {code}")
        origins[code] = origin, offset
    samples, summary, results = measure(data, origins, routing, ref, expected, args.repeats)
    report = {
        "scenario": args.scenario.name,
        "window": ref["window"],
        "snapshot": ref["snapshot"],
        "gtfs_build": ref["gtfs_build"],
        "access_build": ref["access_build"],
        "date": ref["date"],
        "start": ref["start"],
        "deadline": ref["deadline"],
        "policy": ref["policy"],
        "minimum_s": ref["minimum_s"],
        "attribution": ref["attribution"],
        "platform": platform.platform(),
        "python": platform.python_version(),
        "numpy": np.__version__,
        "scipy": scipy.__version__,
        "repeats": args.repeats,
        "warmups_per_origin": 1,
        "load_ms": load_ms,
        "rss_before_mib": rss_before,
        "rss_loaded_mib": rss_loaded,
        "max_sampled_rss_mib": float(samples.rss_mib.max()),
        "verified_reference_points": len(expected),
        "origins": results,
        "timings": summary.to_dict("records"),
    }
    parent = Path("data/reports/routing/benchmarks")
    parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=parent) as tmp:
        out = Path(tmp) / "result"
        out.mkdir()
        samples.to_csv(out / "samples_ms.csv", index=False)
        summary.to_csv(out / "timings.csv", index=False)
        (out / "summary.json").write_text(
            json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8"
        )
        (out / "report.md").write_text(
            f"# One-to-all benchmark\n\n{ref['date']} {clock(start)} to {clock(end)}. "
            f"{args.repeats} timed runs per origin after one warm-up each.\n\n"
            f"Loaded in {load_ms:.1f} ms. Maximum sampled process RSS was {samples.rss_mib.max():.1f} MiB. "
            f"All {len(expected)} reference points matched. All runs reproduced their warm-up.\n\n"
            "Times in milliseconds exclude validation and file export.\n\n```text\n"
            + summary.round(4).to_string(index=False)
            + "\n```\n\n"
            + ref["attribution"]
            + "\n",
            encoding="utf-8",
        )
        saved = out.rename(parent / datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ"))
    print((saved / "report.md").read_text(encoding="utf-8"))
    print("Saved", saved)


if __name__ == "__main__":
    main()
