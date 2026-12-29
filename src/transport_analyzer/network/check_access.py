"""Compare directed point-stop links on their common keys without changing any files."""

import argparse
import json
from pathlib import Path

import duckdb


def compare(folder):
    with duckdb.connect() as db:
        for name in ("access", "egress"):
            db.read_parquet(str(folder / f"{name}.parquet")).create_view(name + "_links")
            if db.sql(f"""SELECT count(*) FROM (
                SELECT point_idx,physical_key FROM {name}_links
                GROUP BY 1,2 HAVING count(*)>1 OR point_idx IS NULL OR physical_key IS NULL
            )""").fetchall()[0][0]:
                raise ValueError(f"Duplicate or missing keys in {name}")
        row = db.sql("""
            SELECT count(a.point_idx) AS access_rows, count(e.point_idx) AS egress_rows,
              count(*) FILTER (WHERE e.point_idx IS NULL) AS access_only,
              count(*) FILTER (WHERE a.point_idx IS NULL) AS egress_only,
              count(*) FILTER (WHERE a.walk_s <> e.walk_s) AS different_seconds,
              count(*) FILTER (WHERE abs(a.total_m-e.total_m)>0.001) AS different_over_1mm,
              max(abs(a.total_m-e.total_m)) AS maximum_difference_m
            FROM access_links a FULL JOIN egress_links e USING(point_idx,physical_key)
        """)
        return dict(zip(row.columns, row.fetchall()[0], strict=True))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--access", required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(compare(args.access), indent=2))


if __name__ == "__main__":
    main()
