"""Build a traceable, snapshot-scoped Kraków transport database."""

import argparse
import csv
import hashlib
import json
import shutil
import struct
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb
from pyproj import Transformer

from transport_analyzer.gtfs import quality

FIELDS = [
    "stop_code",
    "status",
    "preferred_feed",
    "corrected_lon",
    "corrected_lat",
    "group_hash",
    "source_url",
    "verification_date",
    "notes",
]

transfers = "data\\processed\\transfers\\20261228T233323748868Z"


def fingerprint(group):
    return hashlib.sha256(json.dumps(sorted(group), ensure_ascii=False).encode()).hexdigest()


def resolve(group, rule=None):
    """Return one decision per code. None as representative means keep separate."""
    first = group[0]
    if len(group) == 1:
        return "single", first
    if not first[2] or len({r[0] for r in group}) != len(group):
        return "review", None
    if rule and rule["status"] == "approved":
        if rule["group_hash"] != fingerprint(group):
            return "stale", None
        if not rule["source_url"] or not rule["verification_date"]:
            raise ValueError("Approved decisions need evidence and a date")
        if rule["preferred_feed"]:
            if rule["corrected_lon"] or rule["corrected_lat"]:
                raise ValueError("Choose either a feed or a coordinate pair")
            for row in group:
                if row[0] == rule["preferred_feed"]:
                    return "approved", row
            raise ValueError("Unknown preferred feed")
        lon, lat = float(rule["corrected_lon"]), float(rule["corrected_lat"])
        if not (18 < lon < 22 and 49 < lat < 51):
            raise ValueError("Coordinate outside pilot guard bounds")
        return "corrected", (*first[:4], lon, lat)
    if rule:
        return "review", None
    if first[3] and len({r[3:] for r in group}) == 1:
        return "exact", first
    return "review", None


def platforms(db, path, out):
    with path.open(encoding="utf-8-sig", newline="") as f:
        rules = {}
        reader = csv.DictReader(f)
        if reader.fieldnames != FIELDS:
            raise ValueError("Unexpected override columns")
        for rule in reader:
            code = rule["stop_code"]
            if code in rules or rule["status"] not in ("pending", "approved"):
                raise ValueError(f"Invalid or duplicate decision: {code}")
            rules[code] = rule
    groups = defaultdict(list)
    for (
        row
    ) in db.execute("""SELECT feed,stop_id,stop_code,stop_name,stop_lon::DOUBLE,stop_lat::DOUBLE
                        FROM raw_stops ORDER BY feed,stop_id""").fetchall():
        groups[(row[2],) if row[2] else (row[0], row[1])].append(row)
    project = Transformer.from_crs(4326, 2180, always_xy=True)
    physical, mapping, review = [], [], []
    for group in groups.values():
        code = group[0][2]
        status, rep = resolve(group, rules.get(code))
        if rep is None:
            review.append((code, group[0][3], status, fingerprint(group), len(group)))
        for i, row in enumerate(group):
            if i == 0 or rep is None:
                _feed, _sid, _, name, lon, lat = rep or row
                x, y = project.transform(lon, lat, errcheck=True)
                physical.append((len(physical) + 1, code, name, lon, lat, x, y, status))
            mapping.append((*row[:2], len(physical)))
    db.execute("""CREATE TABLE physical_stops(physical_key INTEGER PRIMARY KEY,stop_code VARCHAR,
               stop_name VARCHAR,lon DOUBLE,lat DOUBLE,x_m DOUBLE,y_m DOUBLE,match_status VARCHAR)""")
    db.execute(
        "CREATE TABLE mapping(feed VARCHAR,stop_id VARCHAR,physical_key INTEGER,PRIMARY KEY(feed,stop_id))"
    )
    db.execute("BEGIN TRANSACTION")
    db.executemany("INSERT INTO physical_stops VALUES (?,?,?,?,?,?,?,?)", physical)
    db.executemany("INSERT INTO mapping VALUES (?,?,?)", mapping)
    db.execute("COMMIT")
    quality.write_csv(
        out / "review.csv", "stop_code stop_name status group_hash records", review
    )
    return len(review)


def spatial(db, out):
    import pyarrow as pa
    import pyarrow.parquet as pq

    for table, lon, lat in [
        ("physical_stops", "lon", "lat"),
        ("source_stops", "stop_lon", "stop_lat"),
    ]:
        data = db.sql(f"SELECT * FROM {table}").to_arrow_table()
        points = [
            struct.pack("<BIdd", 1, 1, float(x), float(y))
            for x, y in zip(data[lon].to_pylist(), data[lat].to_pylist(), strict=True)
        ]
        data = data.append_column("geometry", pa.array(points, pa.binary()))
        geo = {
            "version": "1.0.0",
            "primary_column": "geometry",
            "columns": {"geometry": {"encoding": "WKB", "geometry_types": ["Point"]}},
        }
        pq.write_table(
            data.replace_schema_metadata({b"geo": json.dumps(geo).encode()}),
            out / f"{table}.parquet",
            compression="zstd",
        )


def integrate(folder, out, rules):
    if quality.run(folder)["errors"]:
        raise ValueError("Resolve blocking quality issues before integration")
    out.mkdir()
    shutil.copyfile(folder / "manifest.json", out / "manifest.json")
    shutil.copyfile(rules, out / "stop_overrides.csv")
    with duckdb.connect(str(out / "transport.duckdb")) as db:
        db.execute("SET threads=4")
        for feed in "AMT":
            print("Integrating", feed, flush=True)
            quality.load(db, folder / f"GTFS_KRK_{feed}.zip", out)
            for table in quality.KEYS:
                select = f"SELECT '{feed}' AS feed,* FROM {table}"
                if feed == "A":
                    db.execute(f"CREATE TABLE raw_{table} AS {select}")
                else:
                    db.execute(
                        f"CREATE OR REPLACE TABLE raw_{table} AS SELECT * FROM raw_{table} UNION ALL BY NAME {select}"
                    )
                db.execute(f"DROP TABLE {table}")
        pending = platforms(db, out / "stop_overrides.csv", out)
        db.execute("""
        CREATE TABLE routes AS SELECT row_number() OVER(ORDER BY feed,route_id)::INT AS route_key,
          feed||':'||route_id AS route_uid,* FROM raw_routes;
        CREATE TABLE services AS SELECT row_number() OVER(ORDER BY feed,service_id)::INT AS service_key,
          feed||':'||service_id AS service_uid,* FROM
          (SELECT feed,service_id FROM raw_calendar UNION SELECT feed,service_id FROM raw_calendar_dates);
        CREATE TABLE trips AS SELECT row_number() OVER(ORDER BY feed,trip_id)::INT AS trip_key,
          t.feed||':'||trip_id AS trip_uid,t.*,route_key,service_key,
          t.feed||':'||nullif(t.shape_id,'') AS shape_uid,t.feed||':'||nullif(t.block_id,'') AS block_uid
          FROM raw_trips t JOIN routes USING(feed,route_id) JOIN services USING(feed,service_id);
        CREATE TABLE source_stops AS SELECT row_number() OVER(ORDER BY feed,stop_id)::INT AS stop_key,
          feed||':'||stop_id AS stop_uid,s.*,physical_key,used.stop_id IS NOT NULL AS has_calls
          FROM raw_stops s JOIN mapping USING(feed,stop_id)
          LEFT JOIN (SELECT DISTINCT feed,stop_id FROM raw_stop_times) used USING(feed,stop_id);
        CREATE TABLE stop_times AS SELECT trip_key,stop_key,physical_key,e.stop_sequence::BIGINT AS seq,
          e.arrival_time,e.departure_time,e.pickup_type,e.drop_off_type
          FROM raw_stop_times e JOIN trips USING(feed,trip_id) JOIN source_stops USING(feed,stop_id)
          ORDER BY trip_key,seq;
        CREATE TABLE calendar AS SELECT service_key,c.* FROM raw_calendar c JOIN services USING(feed,service_id);
        CREATE TABLE calendar_dates AS SELECT service_key,c.* FROM raw_calendar_dates c JOIN services USING(feed,service_id);
        """)
        counts = {}
        for table in [
            "routes",
            "services",
            "trips",
            "source_stops",
            "physical_stops",
            "stop_times",
            "calendar",
            "calendar_dates",
        ]:
            n = db.execute(f"SELECT count(*) FROM {table}").fetchall()[0][0]
            counts[table] = n
            if table not in ("services", "physical_stops"):
                raw = "stops" if table == "source_stops" else table
                if n != db.execute(f"SELECT count(*) FROM raw_{raw}").fetchall()[0][0]:
                    raise ValueError(f"Row count mismatch: {table}")
            if table not in ("source_stops", "physical_stops"):
                db.table(table).write_parquet(str(out / f"{table}.parquet"), compression="zstd")
        spatial(db, out)
        counts["review_groups"] = pending
        counts["boarding_candidates"] = db.execute(
            "SELECT count(DISTINCT physical_key) FROM source_stops WHERE has_calls"
        ).fetchall()[0][0]
        counts["snapshot"] = folder.name
        (out / "integration.json").write_text(
            json.dumps(counts, indent=2) + "\n", encoding="utf-8"
        )
        print(counts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    args = parser.parse_args()
    base = Path("data/processed") / args.snapshot.name
    base.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=base) as temp:
        out = Path(temp) / "build"
        integrate(args.snapshot, out, Path("config/stop_overrides.csv"))
        print("Saved", out.rename(base / datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")))


if __name__ == "__main__":
    main()
