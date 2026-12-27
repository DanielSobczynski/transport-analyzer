"""Reconstruct source events and check exported Parquet files against a build."""

import argparse
import json
import struct
from pathlib import Path

import duckdb


def validate(folder: Path) -> None:
    import pyarrow.parquet as pq

    with duckdb.connect(str(folder / "transport.duckdb"), read_only=True) as db:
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
            data = pq.ParquetFile(folder / f"{table}.parquet")
            if (
                data.metadata.num_rows
                != db.execute(f"SELECT count(*) FROM {table}").fetchall()[0][0]
            ):
                raise ValueError(f"Row count mismatch: {table}")
            if table in ("physical_stops", "source_stops"):
                if (
                    json.loads(data.schema_arrow.metadata[b"geo"])["primary_column"]
                    != "geometry"
                ):
                    raise ValueError(f"Missing primary geometry: {table}")
                for row in data.read().to_pylist():
                    point = struct.unpack("<BIdd", row["geometry"])
                    if point != (
                        1,
                        1,
                        float(row.get("lon", row.get("stop_lon"))),
                        float(row.get("lat", row.get("stop_lat"))),
                    ):
                        raise ValueError(f"Unexpected point: {table}")
        db.execute("""CREATE TEMP VIEW restored AS
            SELECT t.feed,t.trip_id,s.stop_id,e.seq,e.arrival_time,e.departure_time,e.pickup_type,e.drop_off_type
            FROM stop_times e JOIN trips t USING(trip_key)
            JOIN source_stops s USING(stop_key,physical_key) JOIN physical_stops USING(physical_key)
            WHERE t.feed=s.feed""")
        total = db.execute("SELECT count(*) FROM raw_stop_times").fetchall()[0][0]
        if db.execute("SELECT count(*) FROM restored").fetchall()[0][0] != total:
            raise ValueError("Restored count mismatch")
        missing = db.execute("""SELECT count(*) FROM (
            SELECT feed,trip_id,stop_id,stop_sequence::BIGINT,arrival_time,departure_time,pickup_type,drop_off_type
            FROM raw_stop_times EXCEPT ALL SELECT * FROM restored)""").fetchall()[0][0]
        if missing:
            raise ValueError(f"Missing source events: {missing}")
        print(f"Verified 8 exports and {total} source events")
        print(
            db.sql(
                "SELECT match_status,count(*) FROM physical_stops GROUP BY ALL ORDER BY 1"
            ).fetchall()
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    validate(parser.parse_args().build)
