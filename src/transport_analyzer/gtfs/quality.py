"""Audit a verified Kraków GTFS snapshot without changing the source archives."""

import argparse
import csv
import json
import math
import shutil
import statistics
from itertools import combinations
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import duckdb
from pyproj import Transformer

from transport_analyzer.gtfs.acquire import verify

KEYS = {
    "agency": "agency_id",
    "routes": "route_id",
    "trips": "trip_id",
    "stops": "stop_id",
    "calendar": "service_id",
    "calendar_dates": "service_id,date",
    "shapes": "shape_id,shape_pt_sequence",
    "stop_times": "trip_id,stop_sequence",
}


def load(db, archive, tmp):
    with ZipFile(archive) as z:
        for table in KEYS:
            name = table + ".txt"
            if name not in z.namelist():
                raise ValueError(f"{archive.name}: Kraków audit expects {name}")
            path = tmp / name
            with z.open(name) as src, path.open("wb") as target:
                shutil.copyfileobj(src, target)
            db.execute(
                f"""CREATE TABLE {table} AS SELECT * FROM read_csv(?, header=true,
                       all_varchar=true, delim=',', quote='"', escape='"')""",
                [str(path)],
            )
            path.unlink()


def timeline(db):
    db.execute("""
        CREATE MACRO seconds_gtfs(t) AS CASE
        WHEN regexp_full_match(t, '[0-9]{1,2}:[0-5][0-9]:[0-5][0-9]')
        THEN split_part(t,':',1)::INT*3600 + split_part(t,':',2)::INT*60
             + split_part(t,':',3)::INT END
    """)
    db.execute("""
        CREATE TABLE events AS
        WITH parsed AS (
          SELECT trip_id,stop_id,stop_sequence,try_cast(stop_sequence AS BIGINT) AS seq,
                 seconds_gtfs(arrival_time) AS arr, seconds_gtfs(departure_time) AS dep
          FROM stop_times
        )
        SELECT *, lag(dep) OVER (PARTITION BY trip_id ORDER BY seq,stop_id) AS prev_dep
        FROM parsed
    """)


def audit(db, feed, checks):
    def check(label, sql, level="ERROR"):
        result = db.execute(f"SELECT count(*) FROM ({sql})").fetchone()[0]
        checks.append((feed, label, level, result))

    for table, key in KEYS.items():
        blank = " OR ".join(f"nullif(trim({k}),'') IS NULL" for k in key.split(","))
        check(table + ".blank_key", f"SELECT 1 FROM {table} WHERE {blank}")
        check(
            table + ".duplicate_groups",
            f"SELECT {key} FROM {table} GROUP BY ALL HAVING count(*)>1",
        )
        check(table + ".empty", f"SELECT 1 WHERE NOT EXISTS (SELECT 1 FROM {table})", "WARN")
    db.execute(
        "CREATE VIEW services AS SELECT service_id FROM calendar UNION SELECT service_id FROM calendar_dates"
    )
    for child, parent, key in [
        ("routes", "agency", "agency_id"),
        ("trips", "routes", "route_id"),
        ("trips", "services", "service_id"),
        ("trips", "shapes", "shape_id"),
        ("stop_times", "trips", "trip_id"),
        ("stop_times", "stops", "stop_id"),
    ]:
        clause = "WHERE nullif(trim(shape_id),'') IS NOT NULL" if key == "shape_id" else ""
        check(
            child + ".orphan_" + key,
            f"SELECT 1 FROM {child} ANTI JOIN {parent} USING ({key}) {clause}",
        )
    check("stops.unused", "SELECT 1 FROM stops ANTI JOIN stop_times USING(stop_id)", "WARN")
    check(
        "trips.less_than_two_calls",
        """SELECT trips.trip_id FROM trips LEFT JOIN stop_times
        USING(trip_id) GROUP BY trips.trip_id HAVING count(stop_sequence)<2""",
    )
    check(
        "stops.invalid_position",
        "SELECT 1 FROM stops WHERE NOT coalesce(try_cast(stop_lat AS DOUBLE) BETWEEN -90 AND 90 AND try_cast(stop_lon AS DOUBLE) BETWEEN -180 AND 180,false)",
    )
    check(
        "calendar_dates.invalid",
        "SELECT 1 FROM calendar_dates WHERE try_strptime(date,'%Y%m%d') IS NULL OR coalesce(exception_type,'') NOT IN ('1','2')",
    )
    check(
        "shapes.invalid_sequence",
        "SELECT 1 FROM shapes WHERE NOT coalesce(regexp_full_match(shape_pt_sequence,'[0-9]+'),false)",
    )
    timeline(db)
    for name, predicate in {
        "invalid_sequence": "seq IS NULL OR NOT regexp_full_match(stop_sequence,'[0-9]+')",
        "invalid_or_missing_time": "arr IS NULL OR dep IS NULL",
        "negative_dwell": "dep<arr",
        "negative_travel": "arr<prev_dep",
        "zero_travel": "arr=prev_dep",
    }.items():
        check(
            "events." + name,
            "SELECT 1 FROM events WHERE " + predicate,
            "WARN" if name == "zero_travel" else "ERROR",
        )
    check(
        "events.numeric_sequence_collisions",
        "SELECT trip_id,seq FROM events GROUP BY ALL HAVING count(*)>1",
    )
    return db.execute("""SELECT stop_code,stop_id,stop_name,try_cast(stop_lon AS DOUBLE),
         try_cast(stop_lat AS DOUBLE) FROM stops WHERE nullif(trim(stop_code),'') IS NOT NULL ORDER BY stop_id""").fetchall()


def compare(stops):
    project = Transformer.from_crs(4326, 2180, always_xy=True)
    groups = {}
    for feed, rows in stops.items():
        for code, sid, name, lon, lat in rows:
            if lon is None or lat is None or not (-180 <= lon <= 180 and -90 <= lat <= 90):
                continue
            x, y = project.transform(lon, lat, errcheck=True)
            groups.setdefault(code, []).append((feed, sid, name, lon, lat, x, y))
    output = []
    for code, group in groups.items():
        pairs = [
            (math.dist(a[-2:], b[-2:]), a, b) for a, b in combinations(group, 2) if a[0] != b[0]
        ]
        if pairs:
            d, a, b = max(pairs, key=lambda p: p[0])
            output.append((code, d, len(pairs), len({s[2] for s in group}), *a[:5], *b[:5]))
    return sorted(output, key=lambda row: (-row[1], row[0]))


def write_csv(path, columns, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(columns.split())
        writer.writerows(rows)


def run(folder):
    verify(folder)
    checks = []
    unused = []
    stops = {}
    with TemporaryDirectory() as work:
        for feed in "AMT":
            print("Checking", feed, flush=True)
            with duckdb.connect() as db:
                db.execute("SET threads=4")
                load(db, folder / f"GTFS_KRK_{feed}.zip", Path(work))
                stops[feed] = audit(db, feed, checks)
                unused.extend(
                    (feed, *r)
                    for r in db.execute(
                        "SELECT stop_id,stop_code,stop_name FROM stops ANTI JOIN stop_times USING(stop_id) ORDER BY stop_id"
                    ).fetchall()
                )
    rows = compare(stops)
    out = Path("data/reports") / folder.name / "quality"
    out.mkdir(parents=True, exist_ok=True)
    write_csv(out / "checks.csv", "feed rule severity count", checks)
    write_csv(
        out / "shared_stops.csv",
        "stop_code max_m pairs names feed_a id_a name_a lon_a lat_a feed_b id_b name_b lon_b lat_b",
        rows,
    )
    write_csv(out / "unused_stops.csv", "feed stop_id stop_code stop_name", unused)
    geo = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {
                    "stop_code": r[0],
                    "max_m": r[1],
                    "name_a": r[6],
                    "name_b": r[11],
                    "feed_a": r[4],
                    "feed_b": r[9],
                },
                "geometry": {"type": "LineString", "coordinates": [r[7:9], r[12:14]]},
            }
            for r in rows
            if r[1] > 0
        ],
    }
    (out / "offsets.geojson").write_text(json.dumps(geo, ensure_ascii=False), encoding="utf-8")
    distances = [r[1] for r in rows if r[1] > 0]
    stats = {}
    if distances:
        quantiles = (
            statistics.quantiles(distances, n=100, method="inclusive")
            if len(distances) > 1
            else distances * 99
        )
        stats = {
            "mean": statistics.mean(distances),
            "median": statistics.median(distances),
            "p90": quantiles[89],
            "p95": quantiles[94],
            "p99": quantiles[98],
            "maximum": max(distances),
        }
    result = {
        "snapshot": folder.name,
        "checks": len(checks),
        "errors": sum(n > 0 and level == "ERROR" for _, _, level, n in checks),
        "warnings": sum(n > 0 and level == "WARN" for _, _, level, n in checks),
        "shared": len(rows),
        "different": len(distances),
        "positive_distances_m": stats,
        "above_m": {str(t): sum(d > t for d in distances) for t in (5, 10, 25, 50)},
    }
    (out / "summary.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2), out)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    if run(parser.parse_args().snapshot)["errors"]:
        raise SystemExit(1)
