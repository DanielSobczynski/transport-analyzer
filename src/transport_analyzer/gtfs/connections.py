"""Build consecutive GTFS legs for service days and dated departure windows."""

import argparse
import json
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import duckdb

from transport_analyzer.gtfs import calendar
from transport_analyzer.gtfs.time import service_seconds


def scalar(db, sql):
    return db.execute(sql).fetchall()[0][0]


def templates(db):
    """Run after calendar.resolve, which defines gtfs_s and validates date selection."""
    db.execute("""
        CREATE OR REPLACE TEMP TABLE legs AS
        WITH paired AS (
            SELECT trip_key, seq, lead(seq) OVER w AS next_seq,
                   stop_key AS from_source, lead(stop_key) OVER w AS to_source,
                   physical_key AS from_stop, lead(physical_key) OVER w AS to_stop,
                   gtfs_s(departure_time) AS dep,
                   lead(gtfs_s(arrival_time)) OVER w AS arr,
                   coalesce(nullif(pickup_type,''),'0')::TINYINT AS pickup,
                   lead(coalesce(nullif(drop_off_type,''),'0')::TINYINT) OVER w AS dropoff
            FROM stop_times
            WINDOW w AS (PARTITION BY trip_key ORDER BY seq)
        )
        SELECT * FROM paired WHERE next_seq IS NOT NULL
    """)
    expected = scalar(db, "SELECT count(*) - count(DISTINCT trip_key) FROM stop_times")
    n, invalid = db.execute("""
        SELECT count(*), count(*) FILTER(WHERE next_seq<=seq OR arr<dep
            OR dep IS NULL OR arr IS NULL OR pickup NOT BETWEEN 0 AND 3
            OR dropoff NOT BETWEEN 0 AND 3 OR from_stop IS NULL OR to_stop IS NULL)
        FROM legs
    """).fetchall()[0]
    if n != expected or invalid:
        raise ValueError(f"Expected {expected} legs, got {n} including {invalid} invalid")
    return n


def select_dated(db, start, end):
    db.execute("""
        CREATE OR REPLACE TEMP VIEW dated AS
        SELECT i.service_date,i.trip_key,i.route_key,i.feed,
               dense_rank() OVER(ORDER BY i.service_date,i.trip_key)::INT-1 AS instance_index,
               l.* EXCLUDE(trip_key,dep,arr),
               dep+i.shift_s AS dep_s,arr+i.shift_s AS arr_s,i.shift_s
        FROM legs l JOIN instances i USING(trip_key)
    """)
    db.execute(
        """
        CREATE OR REPLACE TEMP TABLE selected AS
        SELECT * FROM dated WHERE shift_s=0 OR (dep_s>=? AND dep_s<?)
    """,
        [start, end],
    )
    db.execute(
        """CREATE OR REPLACE TEMP TABLE departures AS
        SELECT * EXCLUDE(instance_index),
               dense_rank() OVER(ORDER BY service_date,trip_key)::INT-1 AS instance_index
        FROM selected WHERE dep_s>=? AND dep_s<?""",
        [start, end],
    )


def export_window(path):
    import numpy as np
    import polars as pl

    frame = pl.read_parquet(path / "window.parquet")
    dtype = np.dtype(
        [(k, "<i4") for k in ("dep_s", "arr_s", "from_stop", "to_stop", "instance_index")]
        + [("pickup", "u1"), ("dropoff", "u1")]
    )
    data = np.empty(frame.height, dtype=dtype)
    for field in dtype.names:
        data[field] = frame[field].to_numpy()
    if np.any(data["dep_s"][1:] < data["dep_s"][:-1]):
        raise ValueError("Non-monotone departures")
    np.save(path / "window.npy", data, allow_pickle=False)
    frame.group_by("feed", "service_date").agg(
        pl.len().alias("legs"),
        pl.col("instance_index").n_unique().alias("instances"),
        pl.col("pickup").eq(0).sum().alias("regular_pickups"),
    ).sort("service_date", "feed").write_csv(path / "by_feed.csv")
    return {
        "window_legs": len(data),
        "window_instances": frame["instance_index"].n_unique(),
        "previous_day_legs": frame.filter(pl.col("shift_s") < 0).height,
        "array_bytes": data.nbytes,
        "bytes_per_leg": dtype.itemsize,
    }


def build(db, day, start, end, out, save_templates=False):
    tic = perf_counter()
    info = calendar.report(db, day, start, end, out / "calendar")
    info["templates"] = templates(db)
    if save_templates:
        db.table("legs").write_parquet(str(out / "templates.parquet"), compression="zstd")
    select_dated(db, start, end)
    info["daily_legs"] = scalar(db, "SELECT count(*) FROM selected WHERE shift_s=0")
    expected = (
        scalar(
            db,
            """SELECT count(*) FROM instances JOIN stop_times USING(trip_key)
                          WHERE shift_s=0""",
        )
        - info["scheduled_trips"]
    )
    if info["daily_legs"] != expected:
        raise ValueError("Service-day cardinality mismatch")
    for filename, source in [("daily", "selected WHERE shift_s=0"), ("window", "departures")]:
        db.sql(
            f"SELECT * FROM {source} ORDER BY dep_s, service_date, trip_key, seq"
        ).write_parquet(str(out / f"{filename}.parquet"), compression="zstd")
    info.update(export_window(out))
    info["seconds"] = round(perf_counter() - tic, 3)
    (out / "summary.json").write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(info, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot")
    parser.add_argument("day", type=date.fromisoformat)
    parser.add_argument("--start", type=service_seconds, default="00:00:00")
    parser.add_argument("--minutes", type=int, default=120)
    parser.add_argument("--build")
    parser.add_argument("--templates", action="store_true")
    args = parser.parse_args()
    if args.start >= calendar.DAY or not 1 <= args.minutes <= 1440:
        parser.error("Use a clock time before 24:00 and 1 to 1440 minutes")
    base = Path("data/processed") / args.snapshot
    version = max(
        (
            p
            for p in base.glob("2*")
            if (p / "integration.json").is_file()
            and (p / "transport.duckdb").is_file()
            and (not args.build or args.build == p.name)
        ),
        default=None,
    )
    if not version:
        parser.error("No completed Sprint 1.4 build found")
    parent = Path("data/reports") / base.name / "connections" / version.name
    parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=parent) as tmp:
        out = Path(tmp) / "result"
        with duckdb.connect(str(version / "transport.duckdb"), read_only=True) as db:
            db.execute("SET threads=4")
            build(db, args.day, args.start, args.start + 60 * args.minutes, out, args.templates)
        target = parent / f"{args.day}_{args.start}_{args.minutes}_{Path(tmp).name}"
        print("Saved", out.rename(target))


if __name__ == "__main__":
    main()
