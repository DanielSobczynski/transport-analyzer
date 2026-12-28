"""Read GeoRoute's original GeoPackages and prepare pedestrian analysis inputs."""

import argparse
import hashlib
import json
import tomllib
from pathlib import Path
from tempfile import TemporaryDirectory

import geopandas as gpd
import numpy as np
import pandas as pd

REQUIRED = ("study_area", "analytical_extent", "population_grid", "poi")
BASELINE = {"cells": 33657, "residents": 1162391, "city_residents": 800873, "poi": 11073}


def locate(source=None):
    if source:
        roots = [source, source / "data/processed"]
    else:
        roots = [
            p
            for parent in (Path.cwd().parent, Path.cwd().parent.parent)
            for pattern in ("*/data/processed", "*/*/data/processed")
            for p in parent.glob(pattern)
        ]
    found = {p.resolve() for p in roots if all((p / f"{n}.gpkg").is_file() for n in REQUIRED)}
    if len(found) != 1:
        raise ValueError(
            f"Found {len(found)} complete GeoRoute sources. Pass --source with the folder containing {REQUIRED} GeoPackages."
        )
    return found.pop()


def read(path, kind):
    frame = gpd.read_file(path)
    if (
        frame.empty
        or frame.crs is None
        or frame.geometry.isna().any()
        or frame.geometry.is_empty.any()
        or not frame.is_valid.all()
    ):
        raise ValueError(f"{path.name}: empty, invalid or missing geometry/CRS")
    allowed = ["Point"] if kind == "point" else ["Polygon", "MultiPolygon"]
    if not frame.geom_type.isin(allowed).all():
        raise ValueError(f"{path.name}: expected {kind} features")
    return frame


def unique(frame, key):
    ids = frame[key].astype("string").str.strip()
    if ids.isna().any() or ids.eq("").any() or ids.duplicated().any():
        raise ValueError(f"Missing or duplicate {key}")
    frame[key] = ids


def prepare(source, work):
    files = {n: source / f"{n}.gpkg" for n in (*REQUIRED, "demand_points")}
    city = read(files["study_area"], "polygon").to_crs(2180)
    extent = read(files["analytical_extent"], "polygon").to_crs(2180)
    city_geom = city.geometry.union_all()
    extent_geom = extent.geometry.union_all()
    if not extent_geom.covers(city_geom):
        raise ValueError("City outside analytical extent")
    grid = read(files["population_grid"], "polygon").to_crs(3035)
    unique(grid, "grid_id")
    grid = grid.sort_values("grid_id").reset_index(drop=True)
    pop = pd.to_numeric(grid.population, errors="raise")
    if (
        not np.isfinite(pop).all()
        or pop.isna().any()
        or (pop < 0).any()
        or (pop % 1 != 0).any()
    ):
        raise ValueError("Invalid population")
    grid["population"] = pop.astype("int64")
    if not np.allclose(grid.area, 125**2, atol=1, rtol=0):
        raise ValueError("Unexpected cell area in EPSG:3035")
    if grid.source_year.isna().any() or set(grid.source_year.astype(str)) != {"2021"}:
        raise ValueError("Expected the 2021 grid")
    centers = grid.geometry.centroid
    supplied = files["demand_points"].exists()
    if supplied:
        points = read(files["demand_points"], "point").to_crs(3035)
        unique(points, "grid_id")
        points = points.sort_values("grid_id").reset_index(drop=True)
        if not grid.grid_id.equals(points.grid_id) or not np.array_equal(
            grid.population, points.population
        ):
            raise ValueError("Grid and demand points disagree")
        if (centers.distance(points.geometry) > 0.1).any():
            raise ValueError("Demand point differs from centroid by over 10 cm")
        centers = points.geometry
    if not centers.intersects(extent.to_crs(3035).geometry.union_all()).all():
        raise ValueError("Population centroid outside analytical extent")
    grid = grid[["grid_id", "demand_id", "source_year", "population", "geometry"]].copy()
    unique(grid, "demand_id")
    grid["in_city"] = centers.intersects(city.to_crs(3035).geometry.union_all())
    demand = grid.set_geometry(centers).to_crs(2180)
    poi = read(files["poi"], "point").to_crs(2180)
    unique(poi, "poi_id")
    if poi.category.isna().any() or poi.category.astype(str).str.strip().eq("").any():
        raise ValueError("Missing POI category")
    if not poi.intersects(extent_geom.buffer(0.1)).all():
        raise ValueError("POI outside analytical extent")
    poi = poi.drop(columns=["node_id", "snap_distance_m"], errors="ignore")
    poi["in_city"] = poi.intersects(city_geom)
    result = {
        "cells": len(grid),
        "residents": int(grid.population.sum()),
        "city_residents": int(grid.loc[grid.in_city, "population"].sum()),
        "poi": len(poi),
        "city_poi": int(poi.in_city.sum()),
        "city_km2": round(city_geom.area / 1e6, 2),
        "extent_km2": round(extent_geom.area / 1e6, 2),
        "centroids": "provided" if supplied else "derived",
    }
    result["differences"] = {k: result[k] - v for k, v in BASELINE.items() if result[k] != v}
    result["sha256"] = {}
    for name, file in files.items():
        if file.is_file():
            with file.open("rb") as stream:
                result["sha256"][name] = hashlib.file_digest(stream, "sha256").hexdigest()
    work.mkdir()
    city.to_file(work / "krakow_boundary.gpkg", index=False)
    extent.to_file(work / "analysis_boundary.gpkg", index=False)
    for name, frame in [
        ("population_125m", grid.to_crs(2180)),
        ("demand_points", demand),
        ("poi", poi),
    ]:
        path = work / f"{name}.parquet"
        frame.to_parquet(path, index=False)
        check = gpd.read_parquet(path)
        if len(check) != len(frame) or check.crs.to_epsg() != 2180:
            raise ValueError(f"Export verification failed for {name}")
    poi.groupby("category").size().to_csv(work / "poi_categories.csv", header=["count"])
    (work / "summary.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path)
    parser.add_argument("--check-only", action="store_true")
    args = parser.parse_args()
    source = locate(args.source)
    print("Source", source)
    cfg = tomllib.loads(Path("config/study_area.toml").read_text(encoding="utf-8-sig"))["area"]
    target = Path("data/raw/georoute")
    for key, name in zip(
        ("city_boundary", "analysis_boundary", "population", "poi"),
        (
            "krakow_boundary.gpkg",
            "analysis_boundary.gpkg",
            "population_125m.parquet",
            "poi.parquet",
        ),
        strict=True,
    ):
        if Path(cfg[key]) != target / name:
            parser.error("Custom paths detected. Expected Sprint 0.2 default input paths.")
    if not args.check_only and target.exists() and any(target.iterdir()):
        parser.error(
            f"{target} already contains files. Use --check-only or archive the previous folder first."
        )
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=target.parent) as temp:
        work = Path(temp) / "export"
        report = prepare(source, work)
        print(json.dumps({k: v for k, v in report.items() if k != "sha256"}, indent=2))
        if not args.check_only:
            if target.exists():
                target.rmdir()
            work.rename(target)
            print("Saved", target)


if __name__ == "__main__":
    main()
