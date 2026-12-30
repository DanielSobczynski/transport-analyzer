"""Compute five-minute scheduled accessibility profiles and compare the pilot."""

import argparse
import json
import tomllib
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import duckdb
import geopandas as gpd
import numpy as np
import pandas as pd

from transport_analyzer.gtfs import calendar, connections
from transport_analyzer.network.transfers import read
from transport_analyzer.routing.lesson import clock
from transport_analyzer.routing.multimodal import load_data, transit_times, walking_times
from transport_analyzer.settings import load_settings
from transport_analyzer.temporal.batch import metrics, origins
from transport_analyzer.temporal.schedule import FEEDS, plan, service_counts

STARTS = range(6 * 3600, 22 * 3600 + 1, 300)
GROUP = ["origin_idx", "name", "day", "date", "minutes"]
VALUES = ["residents", "city_residents", "poi", "city_poi"]


def dense_windows(db, days):
    """Fetch one sorted block per day. Keep only departures in [start,start+3600)."""
    calendar.spans(db)
    connections.templates(db)
    end = STARTS[-1] + 3600
    maximum = db.execute("SELECT max(end_s) FROM trip_spans").fetchone()[0]
    for label, day in days.items():
        calendar.resolve(db, day, STARTS[0], end)
        for offset in calendar.offsets(STARTS[0], end, maximum):
            seen = db.execute(
                "SELECT DISTINCT feed FROM instances WHERE shift_s=?", [offset * calendar.DAY]
            ).fetchall()
            if set(FEEDS) - {v[0] for v in seen}:
                raise ValueError(f"Check service coverage near {day}")
        connections.select_dated(db, STARTS[0], end)
        block = db.execute("""SELECT dep_s,arr_s,from_stop,to_stop,instance_index,pickup,dropoff,feed
            FROM departures ORDER BY dep_s,service_date,trip_key,seq""").df()
        departures = block.dep_s.to_numpy()
        legs = list(block.drop(columns="feed").itertuples(index=False, name=None))
        feeds = block.feed.to_numpy()
        for start in STARTS:
            lo, hi = np.searchsorted(departures, [start, start + 3600])
            if set(FEEDS) - set(feeds[lo:hi]):
                raise ValueError(f"Review feed coverage for {day} at {clock(start)}")
            yield label, day, start, legs[lo:hi]


def profiles(frame):
    stats = []
    steps = []
    for key, part in frame.groupby(GROUP, sort=False):
        group = dict(zip(GROUP, key, strict=True))
        part = part.sort_values("start_s")
        if not np.array_equal(part.start_s, np.array(STARTS)):
            raise ValueError("Incomplete or duplicated time series")
        for field in VALUES:
            values = part[field].to_numpy(dtype=np.int64)
            low, high = values.min(), values.max()
            mean = values.mean()
            sd = values.std(ddof=1)
            p10, median, p90 = np.percentile(values, [10, 50, 90])
            delta = np.diff(values)
            stats.append(
                {
                    **group,
                    "metric": field,
                    "samples": len(values),
                    "mean": mean,
                    "median": median,
                    "p10": p10,
                    "p90": p90,
                    "minimum": low,
                    "maximum": high,
                    "range": high - low,
                    "sd": sd,
                    "cv_pct": 100 * sd / mean if mean else None,
                    "stability_pct": 100 * p10 / p90 if p90 else None,
                    "worst_start": clock(STARTS[values.argmin()]),
                    "best_start": clock(STARTS[values.argmax()]),
                    "min_step": delta.min(),
                    "min_step_from": clock(STARTS[delta.argmin()]),
                    "max_step": delta.max(),
                    "max_step_from": clock(STARTS[delta.argmax()]),
                }
            )
        diffs = part[VALUES].diff().iloc[1:].astype("int64").add_prefix("delta_")
        diffs["from_start"] = part.start.iloc[:-1].to_numpy()
        diffs["to_start"] = part.start.iloc[1:].to_numpy()
        steps.append(diffs.assign(**group))
    return pd.DataFrame(stats), pd.concat(steps, ignore_index=True)


def check_pilot(frame, pilot, starts):
    key = ["origin_idx", "day", "date", "minutes", "start"]
    fields = ["cells", *VALUES]
    subset = frame.loc[frame.start_s.isin(starts)]
    matched = subset.merge(
        pilot[key + fields], on=key, how="outer", validate="one_to_one", suffixes=("", "_pilot")
    )
    for col in fields:
        bad = matched[col].ne(matched[col + "_pilot"])
        if bad.any():
            row = matched.loc[bad, key].iloc[0].to_dict()
            raise ValueError(f"Pilot mismatch in {col} at {row}")
    return len(matched)


def run(grid, pilot, config, out):
    tic = perf_counter()
    days, starts, codes, baseline = plan(config)
    if not set(starts) <= set(STARTS):
        raise ValueError("Pilot departures must be on the 06:00 to 22:00 five-minute grid")
    prior = read(pilot)
    spatial = read(grid)
    info = read(Path(spatial["scenario"]))
    _, routing = load_settings(Path.cwd())
    for k in ("snapshot", "access_build", "gtfs_build", "minimum_s", "policy"):
        if prior[k] != info[k]:
            raise ValueError(f"Pilot and scenario disagree on {k}")
    if routing.min_transfer_s != prior["minimum_s"] or routing.max_journey_min < 60:
        raise ValueError("Incompatible routing settings")
    root = Path("data/processed")
    window = (
        Path("data/reports")
        / info["snapshot"]
        / "connections"
        / info["gtfs_build"]
        / info["window"]
    )
    data = load_data(root, window, root / "access" / info["access_build"], routing)
    stops = gpd.read_parquet(
        root / "transfers" / data.manifest["transfer_build"] / "transfer_stops.parquet"
    )
    places = origins(data, stops, codes)
    if {str(i): p["code"] for i, p in places.items()} != {
        i: p["code"] for i, p in prior["origins"].items()
    }:
        raise ValueError("Pilot origins differ")
    walks = {i: walking_times(data.points, i, data.graph, 3600) for i in places}
    dbpath = root / info["snapshot"] / info["gtfs_build"] / "transport.duckdb"
    rows = []
    with duckdb.connect(str(dbpath), read_only=True) as db:
        db.execute("SET threads=4")
        counts = service_counts(db, days)
        if not counts.all_active.all():
            raise ValueError("Missing daily service")
        for label, day, start, legs in dense_windows(db, days):
            if start % 3600 == 0:
                print(day, clock(start), len(rows) // 4, "queries completed", flush=True)
            for idx, place in places.items():
                transit, *_ = transit_times(
                    idx,
                    data.access,
                    data.egress,
                    legs,
                    data.paths,
                    start,
                    start + 3600,
                    prior["minimum_s"],
                    prior["policy"],
                )
                for record in metrics(data.frames, walks[idx], transit):
                    if record["mode"] == "combined":
                        rows.append(
                            {
                                "origin_idx": idx,
                                "name": place["name"],
                                "day": label,
                                "date": str(day),
                                "start_s": start,
                                "start": clock(start),
                                **record,
                            }
                        )
    frame = pd.DataFrame(rows)
    checked = check_pilot(frame, pd.read_csv(pilot / "comparison.csv"), starts)
    stats, steps = profiles(frame)
    report = {
        "pilot": pilot.name,
        "origins": prior["origins"],
        "dates": {k: str(v) for k, v in days.items()},
        "baseline": baseline,
        "scenarios": len(rows) // 4,
        "step_minutes": 5,
        "samples": len(STARTS),
        "pilot_rows_verified": checked,
        "snapshot": info["snapshot"],
        "gtfs_build": info["gtfs_build"],
        "access_build": info["access_build"],
        "policy": info["policy"],
        "minimum_s": info["minimum_s"],
        "attribution": info["attribution"],
        "compute_seconds": round(perf_counter() - tic, 2),
    }
    out.mkdir()
    for name, table in (
        ("profiles", frame),
        ("statistics", stats),
        ("sensitivity", steps),
        ("calendar", counts),
    ):
        table.to_csv(
            out / f"{name}.csv", index=False, encoding="utf-8-sig", float_format="%.5f"
        )
    (out / "summary.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    page = Path("web/profiles.html").read_text(encoding="utf-8")
    payload = json.dumps(
        {"meta": report, "rows": frame.to_dict("records")}, ensure_ascii=False, allow_nan=False
    ).replace("<", "\\u003c")
    (out / "profiles.html").write_text(page.replace("<!--DATA-->", payload), encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--grid", required=True, type=Path)
    parser.add_argument("--temporal", required=True, type=Path)
    parser.add_argument("--config", default=Path("config/temporal.toml"), type=Path)
    args = parser.parse_args()
    parent = Path("data/reports/dense")
    parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=parent) as tmp:
        out = Path(tmp) / "result"
        report = run(
            args.grid,
            args.temporal,
            tomllib.loads(args.config.read_text(encoding="utf-8")),
            out,
        )
        saved = out.rename(parent / datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ"))
    print(json.dumps(report, indent=2, ensure_ascii=False))
    print("Saved", saved)


if __name__ == "__main__":
    main()
