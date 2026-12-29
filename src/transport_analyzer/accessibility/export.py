"""Publish a static web catalogue from compatible Sprint 4.1 grids."""

import argparse
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely

from transport_analyzer.accessibility.grid import LIMITS, MODES, classify
from transport_analyzer.gtfs.time import service_seconds
from transport_analyzer.settings import load_settings

NULL = 65535


def encode(value):
    return json.dumps(
        value, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    ).encode()


def asset(out, name, ext, content):
    digest = hashlib.sha256(content).hexdigest()
    filename = f"{name}-{digest[:20]}.{ext}"
    (out / filename).write_bytes(content)
    return {"file": filename, "bytes": len(content), "sha256": digest}


def layer(frame, fields):
    geo = frame.to_crs(4326)
    geom = shapely.set_precision(geo.geometry.to_numpy(), 1e-6)
    if shapely.is_empty(geom).any() or not shapely.is_valid(geom).all():
        raise ValueError("Invalid web geometry")
    if hasattr(shapely, "orient_polygons"):
        geom = shapely.orient_polygons(geom)
    else:
        from shapely.ops import orient

        geom = [orient(g, sign=1) for g in geom]
    geo = geo.set_geometry(geom)
    features = []
    for feature in geo[["point_idx", *fields, "geometry"]].iterfeatures(drop_id=True):
        feature["id"] = int(feature["properties"].pop("point_idx"))
        features.append(feature)
    return encode({"type": "FeatureCollection", "features": features})


def read_grid(folder):
    meta = json.loads((folder / "summary.json").read_text(encoding="utf-8"))
    h = service_seconds(meta["deadline"]) - service_seconds(meta["start"])
    if not 3600 <= h < NULL:
        raise ValueError("Window must cover 60 minutes and fit uint16 seconds")
    package = folder / "accessibility.gpkg"
    cells = (
        gpd.read_parquet(folder / "cells.parquet")
        .sort_values("point_idx")
        .reset_index(drop=True)
    )
    poi = gpd.read_file(package, layer="poi").sort_values("point_idx").reset_index(drop=True)
    origin = gpd.read_file(package, layer="origin")
    if (
        len(cells) != meta["cells"]
        or len(poi) != meta["poi"]
        or int(cells.population.sum()) != meta["residents"]
    ):
        raise ValueError("Grid counts differ from metadata")
    for f, kind in (
        (cells, ["Polygon", "MultiPolygon"]),
        (poi, ["Point"]),
        (origin, ["Point"]),
    ):
        if (
            f.crs is None
            or f.crs.to_epsg() != 2180
            or not f.geom_type.isin(kind).all()
            or not f.is_valid.all()
            or f.is_empty.any()
        ):
            raise ValueError("Invalid input geometry")
    if (
        cells.population.isna().any()
        or not pd.api.types.is_integer_dtype(cells.population)
        or cells.population.lt(0).any()
        or poi.category.isna().any()
    ):
        raise ValueError("Invalid population or POI category")
    for f in (cells, poi):
        if not f.in_city.isin([True, False]).all():
            raise ValueError("Invalid city flags")
        f["in_city"] = f.in_city.astype(bool)
        for col in MODES.values():
            f[col] = f[col].astype("Float64")
    labels = pd.concat(
        [f[["point_idx", *MODES.values(), "best_mode"]] for f in (cells, poi)],
        ignore_index=True,
    )
    if not np.array_equal(labels.point_idx, np.arange(len(labels))):
        raise ValueError("Expected dense cell indices followed by POI indices")
    classify(labels, h)
    idx = meta["origin_idx"]
    if (
        len(origin) != 1
        or origin.point_idx.iloc[0] != idx
        or not 0 <= idx < len(labels)
        or labels.best_s.fillna(-1).iloc[idx] != 0
    ):
        raise ValueError("Invalid origin")
    target = (
        cells.geometry.iloc[idx] if idx < len(cells) else poi.geometry.iloc[idx - len(cells)]
    )
    if not target.covers(origin.geometry.iloc[0]):
        raise ValueError("Origin geometry mismatch")
    point = origin.to_crs(4326).geometry.iloc[0]
    meta["coordinates"] = [round(point.x, 6), round(point.y, 6)]
    raw = (
        labels[["walk_s", "transit_s"]]
        .astype("Float64")
        .to_numpy(dtype=float, na_value=NULL)
        .astype("<u2")
        .tobytes()
    )
    times = np.frombuffer(raw, dtype="<u2").reshape(-1, 2)
    if not np.array_equal(
        times.min(axis=1), labels.best_s.to_numpy(dtype=float, na_value=NULL)
    ):
        raise ValueError("Binary round trip failed")
    ref = pd.read_csv(folder / "coverage.csv").set_index(
        ["mode", "minutes"], verify_integrity=True
    )
    metrics = []
    for mode, values in zip(MODES, [times[:, 0], times[:, 1], times.min(axis=1)], strict=True):
        for m in LIMITS:
            mask = values <= 60 * m
            c, p = cells[mask[: len(cells)]], poi[mask[len(cells) :]]
            row = {
                "cells": len(c),
                "residents": int(c.population.sum()),
                "city_residents": int(c.loc[c.in_city, "population"].sum()),
                "poi": len(p),
                "city_poi": int(p.in_city.sum()),
            }
            if row != ref.loc[(mode, m)].to_dict():
                raise ValueError(f"Coverage mismatch for {mode} at {m} minutes")
            metrics.append({"mode": mode, "minutes": m, **row})
    return meta, cells, poi, raw, metrics


def build(folders, boundary, out):
    if not folders or len({p.resolve() for p in folders}) != len(folders):
        raise ValueError("Select distinct grid folders")
    out.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out) as tmp:
        stage = Path(tmp)
        scenarios = []
        for i, folder in enumerate(folders):
            meta, cells, poi, raw, metrics = read_grid(folder)
            signature = (meta["snapshot"], meta["access_build"], meta["attribution"])
            static = [
                cells[["grid_id", "population", "source_year", "in_city", "geometry"]],
                poi[["poi_id", "category", "in_city", "geometry"]],
            ]
            if i == 0:
                base = static
                version = signature
                city = gpd.read_file(boundary)[["geometry"]].reset_index(drop=True)
                city["point_idx"] = city.index
                layers = {
                    "cells": asset(
                        stage, "cells", "geojson", layer(cells, ["population", "in_city"])
                    ),
                    "poi": asset(stage, "poi", "geojson", layer(poi, ["category", "in_city"])),
                    "city": asset(stage, "city", "geojson", layer(city, [])),
                }
                catalog = {
                    "schema": 1,
                    "snapshot": meta["snapshot"],
                    "access_build": meta["access_build"],
                    "timezone": "Europe/Warsaw",
                    "attribution": meta["attribution"],
                    "layers": layers,
                    "cells": len(cells),
                    "poi": len(poi),
                    "residents": int(cells.population.sum()),
                    "format": "uint16le-interleaved-walk-transit-seconds",
                    "missing": NULL,
                    "thresholds_min": list(LIMITS),
                    "scenarios": scenarios,
                }
            elif signature != version or any(
                not x.equals(y) for x, y in zip(static, base, strict=True)
            ):
                raise ValueError("Incompatible geometry, point attributes or source builds")
            item = {
                k: meta[k] for k in ("date", "start", "deadline", "origin_idx", "coordinates")
            }
            item.update(
                id=folder.name, times=asset(stage, "times", "bin", raw), metrics=metrics
            )
            if any(s["id"] == item["id"] for s in scenarios):
                raise ValueError("Duplicate grid folder names")
            scenarios.append(item)
        manifest = stage / "manifest.json"
        manifest.write_bytes(encode(catalog))
        for path in stage.iterdir():
            if path != manifest:
                path.replace(out / path.name)
        manifest.replace(out / manifest.name)
    return catalog


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--grid", nargs="+", type=Path, required=True)
    args = parser.parse_args()
    area, _ = load_settings(Path.cwd())
    out = Path("web/data")
    catalog = build(args.grid, Path(area.city_boundary), out)
    print("Scenarios:", len(catalog["scenarios"]))
    for key, entry in catalog["layers"].items():
        print(key, entry["bytes"], "bytes")
    print("Bytes per time array:", catalog["scenarios"][0]["times"]["bytes"])
    print("Saved", out / "manifest.json")


if __name__ == "__main__":
    main()
