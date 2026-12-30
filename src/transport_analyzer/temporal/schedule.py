"""Resolve a matched sample of nominal local GTFS departure windows."""

from datetime import date

import pandas as pd

from transport_analyzer.gtfs import calendar, connections
from transport_analyzer.gtfs.time import service_seconds

FEEDS = ("A", "M", "T")


def plan(config):
    days = {key: date.fromisoformat(value) for key, value in config["days"].items()}
    cfg = config["experiment"]
    starts = sorted(service_seconds(t) for t in cfg["starts"])
    codes = cfg["origins"]
    if any(not x or len(set(x)) != len(x) for x in (days.values(), starts, codes)):
        raise ValueError("Choose distinct dates, starts and origins")
    if (
        len(days) < 2
        or len(starts) < 2
        or cfg["baseline"] not in days
        or starts[-1] + 3600 > calendar.DAY
    ):
        raise ValueError("Use a baseline, two or more days and departures, ending by midnight")
    return days, starts, codes, cfg["baseline"]


def service_counts(db, days):
    records = []
    for label, day in days.items():
        keys = calendar.active_services(db, day)
        counts = dict(
            db.execute(
                "SELECT feed,count(*) FROM trips WHERE service_key IN (SELECT unnest(?::INTEGER[])) GROUP BY feed",
                [keys],
            ).fetchall()
        )
        records.append(
            {
                "day": label,
                "date": day.isoformat(),
                "weekday": calendar.WEEK.split(",")[day.weekday()],
                **{feed: counts.get(feed, 0) for feed in FEEDS},
                "total": sum(counts.values()),
                "all_active": all(counts.get(f, 0) > 0 for f in FEEDS),
            }
        )
    return pd.DataFrame(records)


def windows(db, days, starts):
    """Reuse templates. Resolve previous-day overflow per sampled interval."""
    calendar.spans(db)
    connections.templates(db)
    max_arrival = db.execute("SELECT max(end_s) FROM trip_spans").fetchone()[0]
    for label, day in days.items():
        calendar.resolve(db, day, starts[0], starts[-1] + 3600)
        connections.select_dated(db, starts[0], starts[-1] + 3600)
        for start in starts:
            end = start + 3600
            for shift in calendar.offsets(start, end, max_arrival):
                feeds = {
                    r[0]
                    for r in db.execute(
                        "SELECT DISTINCT feed FROM instances WHERE shift_s=?",
                        [shift * calendar.DAY],
                    ).fetchall()
                }
                if set(FEEDS) - feeds:
                    raise ValueError(
                        f"Check neighbouring service day coverage for {day} at {start}"
                    )
            frame = db.execute(
                """SELECT dep_s,arr_s,from_stop,to_stop,instance_index,pickup,dropoff,feed
                FROM departures WHERE dep_s>=? AND dep_s<? ORDER BY dep_s,service_date,trip_key,seq""",
                [start, end],
            ).df()
            if set(FEEDS) - set(frame.feed):
                raise ValueError(
                    f"Missing feed departures for {day} at {start}. Review sample."
                )
            yield label, day, start, frame
