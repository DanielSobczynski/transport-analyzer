"""Population-weighted access to scheduled stops, independent of departure time."""

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

import geopandas as gpd
import pandas as pd

BUDGETS = (5, 10, 15)
GROUPS = ("study_area", "city", "outside_city")


def classify(points, meta):
    """Use the original network attachment. Flag possible alternative attachments."""
    speed = float(meta["walking_speed_kmh"])
    limit = float(meta["access"]["limit_m"])
    if not (
        0 < speed < float("inf") and speed * max(BUDGETS) * 1000 / 60 <= limit < float("inf")
    ):
        raise ValueError("Access search does not cover 15 minutes at this speed")
    if points.empty or points.crs is None or points.crs.to_epsg() != 2180:
        raise ValueError("Expected demand points in EPSG:2180")
    if not points.geom_type.eq("Point").all() or points.geometry.is_empty.any():
        raise ValueError("Invalid point geometry")
    p = points[
        [
            "point_idx",
            "population",
            "in_city",
            "snap_status",
            "access_best_s",
            "access_alt_s",
            "geometry",
        ]
    ].copy()
    if p.point_idx.isna().any() or not p.point_idx.is_unique:
        raise ValueError("Invalid point identifiers")
    if p.in_city.isna().any() or not pd.api.types.is_bool_dtype(p.in_city):
        raise ValueError("Invalid city flags")
    if p.population.isna().any() or (p.population < 0).any() or (p.population % 1 != 0).any():
        raise ValueError("Invalid population")
    p["population"] = p.population.astype("int64")
    if not p.snap_status.isin(["main", "local", "too_far"]).all():
        raise ValueError("Unexpected snap status")
    for col in ("access_best_s", "access_alt_s"):
        values = p[col].dropna()
        if (values < 0).any() or (values > limit * 3.6 / speed + 1).any():
            raise ValueError("Invalid access time")
        p[col] = p[col].astype("Int64")
    if (p.snap_status.eq("too_far") != points.node_idx.isna()).any() or (
        p.access_alt_s.notna() & ~p.snap_status.eq("local")
    ).any():
        raise ValueError("Inconsistent network attachment")
    if (points.node_idx.isna() & p.access_best_s.notna()).any():
        raise ValueError("Unattached point has a walk time")
    for city, key in [(False, "demand"), (True, "city_demand")]:
        part = p.loc[p.in_city] if city else p
        ref = meta["access"][key]
        checks = {
            "points": len(part),
            "residents": part.population.sum(),
            "reached_residents": part.loc[part.access_best_s.notna(), "population"].sum(),
            "unsnapped_residents": part.loc[part.snap_status.eq("too_far"), "population"].sum(),
            "alternative_only_residents": part.loc[
                part.access_best_s.isna() & part.access_alt_s.notna(), "population"
            ].sum(),
        }
        for name, value in checks.items():
            if ref[name] != value:
                raise ValueError(f"Access summary mismatch: {key}.{name}")
    p["area"] = p.in_city.map({True: "city", False: "outside_city"})
    for minutes in BUDGETS:
        seconds = minutes * 60
        name = f"status_{minutes}"
        p[name] = "no_link"
        p.loc[p.access_alt_s.le(seconds).fillna(False), name] = "alternative_only"
        p.loc[p.access_best_s.le(seconds).fillna(False), name] = "covered"
        p.loc[p.snap_status.eq("too_far"), name] = "unsnapped"
    return p


def summarize(p):
    rows = []
    for group in GROUPS:
        part = p if group == "study_area" else p.loc[p["area"] == group]
        total = int(part.population.sum())
        for minutes in BUDGETS:
            counts = part.groupby(f"status_{minutes}").population.sum()
            row = {
                k: int(counts.get(k, 0))
                for k in ("covered", "alternative_only", "no_link", "unsnapped")
            }
            if sum(row.values()) != total:
                raise ValueError("Population accounting failed")
            rows.append(
                dict(
                    area=group,
                    minutes=minutes,
                    residents=total,
                    **row,
                    coverage_pct=round(100 * row["covered"] / total, 4) if total else None,
                )
            )
    return pd.DataFrame(rows)


def build(access, root):
    meta = json.loads((access / "summary.json").read_text(encoding="utf-8"))
    p = classify(gpd.read_parquet(access / "demand.parquet"), meta)
    table = summarize(p)
    root.mkdir(exist_ok=True, parents=True)
    dest = root / datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    with TemporaryDirectory(dir=root) as tmp:
        out = Path(tmp) / "result"
        out.mkdir()
        table.to_csv(out / "coverage.csv", index=False)
        p.to_file(
            out / "coverage.gpkg", layer="demand", driver="GPKG", index=False, engine="pyogrio"
        )
        report = {k: meta[k] for k in ("snapshot", "walking_speed_kmh", "attribution")}
        report.update(
            access_build=access.name,
            limit_m=meta["access"]["limit_m"],
            minutes=BUDGETS,
            source="GUS NSP 2021, ZTP Kraków",
            indicator="first_mile_walk_only",
        )
        (out / "summary.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        out.rename(dest)
    return dest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--access", required=True, type=Path)
    parser.add_argument("--out", type=Path, default=Path("data/reports/coverage"))
    args = parser.parse_args()
    dest = build(args.access, args.out)
    print((dest / "coverage.csv").read_text(encoding="utf-8"))
    print("Saved", dest)


if __name__ == "__main__":
    main()
