"""Resolve scheduled services and select dated trip instances for the Kraków pilot."""

import argparse
import csv
import json
from datetime import date, timedelta
from pathlib import Path

import duckdb

from transport_analyzer.gtfs.time import service_seconds

WEEK = "monday,tuesday,wednesday,thursday,friday,saturday,sunday"
DAY = 86400


def active_services(db, day: date) -> list[int]:
    """Apply dated exceptions after filtering inclusive weekly validity ranges."""
    weekday = WEEK.split(",")[day.weekday()]
    stamp = day.strftime("%Y%m%d")
    rows = db.execute(
        f"""
        WITH weekly AS (
            SELECT service_key FROM calendar
            WHERE ? BETWEEN start_date AND end_date AND {weekday}='1'
        ), changes AS (
            SELECT service_key, exception_type FROM calendar_dates WHERE date=?
        ), included AS (
            SELECT service_key FROM weekly
            UNION SELECT service_key FROM changes WHERE exception_type='1'
        )
        SELECT service_key FROM included
        EXCEPT SELECT service_key FROM changes WHERE exception_type='2'
        ORDER BY service_key
    """,
        [stamp, stamp],
    ).fetchall()
    return [r[0] for r in rows]


def spans(db):
    """Use first departure and final arrival. Source chronology is audited in Sprint 1.3."""
    db.execute("""
        CREATE OR REPLACE TEMP MACRO gtfs_s(t) AS
          3600*split_part(t,':',1)::INTEGER + 60*split_part(t,':',2)::INTEGER
          + split_part(t,':',3)::INTEGER
    """)
    db.execute("""
        CREATE OR REPLACE TEMP TABLE trip_spans AS
        SELECT trip_key, gtfs_s(arg_min(departure_time,seq)) AS start_s,
               gtfs_s(arg_max(arrival_time,seq)) AS end_s
        FROM stop_times GROUP BY trip_key
    """)


def offsets(start: int, end: int, max_arrival: int) -> range:
    """Candidate service days intersecting the half-open, nominal clock interval."""
    if not 0 <= start < DAY or end <= start or max_arrival < 0:
        raise ValueError("Invalid clock interval or trip horizon")
    return range((start - max_arrival) // DAY + 1, (end - 1) // DAY + 1)


def resolve(db, day, start, end):
    spans(db)
    horizon = db.execute("SELECT max(end_s) FROM trip_spans").fetchall()[0][0]
    if horizon is None:
        raise ValueError("Empty timetable")
    db.execute(
        "CREATE OR REPLACE TEMP TABLE active(service_date DATE, service_key INTEGER, shift_s INTEGER)"
    )
    covered = []
    for shift in sorted({0, *offsets(start, end, horizon)}):
        service_day = day + timedelta(days=shift)
        keys = active_services(db, service_day)
        if keys:
            db.executemany(
                "INSERT INTO active VALUES (?,?,?)",
                [(service_day, k, shift * DAY) for k in keys],
            )
        covered.append(service_day)
    db.execute("""
        CREATE OR REPLACE TEMP VIEW instances AS
        SELECT a.service_date,a.service_key,s.service_id,t.feed,t.trip_key,t.trip_uid,t.route_key,
               a.shift_s,p.start_s+a.shift_s AS start_s,p.end_s+a.shift_s AS end_s
        FROM active a JOIN services s USING(service_key) JOIN trips t USING(service_key)
        JOIN trip_spans p USING(trip_key)
    """)
    db.execute(
        """CREATE OR REPLACE TEMP TABLE candidates AS
        SELECT * FROM instances WHERE start_s < ? AND end_s > ?""",
        [end, start],
    )
    return covered


def report(db, day, start, end, folder):
    days = resolve(db, day, start, end)
    daily = db.execute("""SELECT feed,service_id,service_key,count(*) FROM instances
        WHERE shift_s=0 GROUP BY ALL ORDER BY feed,service_id""").fetchall()
    window = db.execute("""SELECT service_date,feed,count(*) FROM candidates
        GROUP BY ALL ORDER BY service_date,feed""").fetchall()
    # A missing service can mean no operation or incomplete feed coverage.
    feeds = {r[0] for r in db.execute("SELECT DISTINCT feed FROM services").fetchall()}
    seen = set(db.execute("SELECT DISTINCT service_date,feed FROM instances").fetchall())
    gaps = [f"{d} {f}" for d in days for f in sorted(feeds) if (d, f) not in seen]
    result = {
        "service_date": str(day),
        "start_s": start,
        "end_s": end,
        "scheduled_trips": sum(r[-1] for r in daily),
        "window_candidates": sum(r[-1] for r in window),
        "from_previous_days": sum(n for d, _, n in window if d < day),
        "no_active_trips_check_coverage": gaps,
    }
    folder.mkdir(parents=True, exist_ok=True)
    for name, header, rows in [
        ("services", "feed service_id service_key trips", daily),
        ("window", "service_date feed trip_instances", window),
    ]:
        with (folder / f"{name}.csv").open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(header.split())
            writer.writerows(rows)
    db.sql("SELECT * FROM instances WHERE shift_s=0 ORDER BY trip_key").write_parquet(
        str(folder / "daily_trips.parquet")
    )
    db.sql("SELECT * FROM candidates ORDER BY start_s,trip_key").write_parquet(
        str(folder / "window_trips.parquet")
    )
    (folder / "summary.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2), folder)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot")
    parser.add_argument("day", type=date.fromisoformat)
    parser.add_argument("--start", type=service_seconds, default="00:00:00")
    parser.add_argument("--minutes", type=int, default=1440)
    parser.add_argument("--build", help="Pin a completed build directory name")
    args = parser.parse_args()
    if args.start >= DAY or not 1 <= args.minutes <= 1440:
        parser.error("Use a clock time before 24:00 and 1 to 1440 minutes")
    base = Path("data/processed") / args.snapshot
    builds = [
        p
        for p in base.glob("2*")
        if (p / "integration.json").is_file()
        and (p / "transport.duckdb").is_file()
        and (not args.build or args.build == p.name)
    ]
    if not builds:
        parser.error("No completed build found. Run Sprint 1.4 integration first.")
    build = max(builds, key=lambda p: p.name)
    folder = (
        Path("data/reports")
        / base.name
        / "calendar"
        / build.name
        / f"{args.day}_{args.start}_{args.minutes}"
    )
    with duckdb.connect(str(build / "transport.duckdb"), read_only=True) as db:
        db.execute("SET threads=4")
        report(db, args.day, args.start, args.start + 60 * args.minutes, folder)


if __name__ == "__main__":
    main()
