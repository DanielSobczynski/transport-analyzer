"""Export validated population cells and cumulative grid isochrones for QGIS."""

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

import geopandas as gpd
import numpy as np
import pandas as pd

from transport_analyzer.gtfs.time import service_seconds
from transport_analyzer.settings import load_settings

LIMITS = (15, 30, 45, 60)
MODES = {"walk_only": "walk_s", "via_transit": "transit_s", "combined": "best_s"}


def classify(frame, horizon):
    frame = frame.copy()
    for col in MODES.values():
        values = frame[col].dropna()
        if not (values.between(0, horizon) & (values % 1 == 0)).all():
            raise ValueError(f"Invalid durations in {col}")
    walk, transit, best = (
        frame[k].to_numpy(dtype=float, na_value=np.inf) for k in MODES.values()
    )
    mode = np.select(
        [np.isinf(best), walk <= transit], ["unreached", "walk"], default="transit"
    )
    if not np.array_equal(best, np.minimum(walk, transit)) or not np.array_equal(
        frame.best_mode, mode
    ):
        raise ValueError("Inconsistent optimal duration or mode")
    frame["best_min"] = frame.best_s.astype("Float64") / 60
    frame["time_band"] = np.select(
        [best <= m * 60 for m in LIMITS] + [np.isfinite(best)],
        ["00-15", "15-30", "30-45", "45-60", ">60"],
        default="unreached",
    )
    return frame


def spatial_join(grid, demand):
    for frame in (grid, demand):
        if frame.grid_id.isna().any() or not frame.grid_id.is_unique:
            raise ValueError("Missing or duplicate grid_id")
        if (
            frame.crs is None
            or frame.crs.to_epsg() != 2180
            or not frame.is_valid.all()
            or frame.is_empty.any()
        ):
            raise ValueError("Invalid geometry or CRS")
    if (
        not grid.geom_type.isin(["Polygon", "MultiPolygon"]).all()
        or not demand.geom_type.eq("Point").all()
    ):
        raise ValueError("Unexpected geometry type")
    cells = grid.reset_index(drop=True)
    if len(cells) != len(demand) or not cells.grid_id.isin(demand.grid_id).all():
        raise ValueError("Grid coverage mismatch")
    aligned = demand.set_index("grid_id").loc[cells.grid_id].reset_index()
    for key in ("population", "in_city", "demand_id", "source_year"):
        if cells[key].isna().any() or not np.array_equal(cells[key], aligned[key]):
            raise ValueError(f"Grid mismatch in {key}")
    if not cells.geometry.covers(aligned.geometry, align=False).all():
        raise ValueError("Demand point outside its cell")
    fields = [
        "point_idx",
        *MODES.values(),
        "best_mode",
        "is_origin",
        "best_min",
        "time_band",
        "snap_status",
    ]
    return cells.join(aligned[fields])


def aggregate(cells, poi, ref):
    records = []
    for mode, col in MODES.items():
        for m in LIMITS:
            c = cells.loc[cells[col].le(60 * m).fillna(False)]
            p = poi.loc[poi[col].le(60 * m).fillna(False)]
            counts = {
                "residents": int(c.population.sum()),
                "city_residents": int(c.loc[c.in_city, "population"].sum()),
                "poi": len(p),
                "city_poi": int(p.in_city.sum()),
            }
            if counts != ref[mode].get(str(m)):
                raise ValueError(f"Scenario totals differ for {mode} at {m} minutes")
            records.append({"mode": mode, "minutes": m, "cells": len(c), **counts})
    return pd.DataFrame(records)


def zones(cells):
    rows = []
    for m in LIMITS:
        selected = cells.loc[cells.best_s.le(m * 60).fillna(False)]
        if selected.empty:
            continue
        shape = selected.geometry.union_all(grid_size=0.001)
        if shape.is_empty or not shape.is_valid:
            raise ValueError("Invalid dissolved geometry")
        rows.append(
            {
                "minutes": m,
                "cells": len(selected),
                "residents": int(selected.population.sum()),
                "geometry": shape,
            }
        )
    return gpd.GeoDataFrame(
        rows,
        columns=["minutes", "cells", "residents", "geometry"],
        geometry="geometry",
        crs=cells.crs,
    )


def build(scenario, grid_path, out):
    ref = json.loads((scenario / "summary.json").read_text(encoding="utf-8"))
    horizon = service_seconds(ref["deadline"]) - service_seconds(ref["start"])
    if horizon < 3600:
        raise ValueError("A full 60-minute horizon is required")
    demand, poi = (
        classify(gpd.read_parquet(scenario / f"{k}.parquet"), horizon)
        for k in ("demand", "poi")
    )
    cells = spatial_join(gpd.read_parquet(grid_path), demand)
    if (
        poi.crs != cells.crs
        or not poi.geom_type.eq("Point").all()
        or not poi.is_valid.all()
        or poi.is_empty.any()
    ):
        raise ValueError("Invalid POI geometry or CRS")
    points = pd.concat(
        [f[["point_idx", "is_origin", "best_s", "geometry"]] for f in (demand, poi)],
        ignore_index=True,
    )
    origin = points.loc[points.is_origin]
    if (
        not np.array_equal(np.sort(points.point_idx), np.arange(len(points)))
        or len(origin) != 1
        or origin.point_idx.iloc[0] != ref["origin_idx"]
        or origin.best_s.fillna(-1).iloc[0] != 0
        or not np.allclose(
            [origin.geometry.x.iloc[0], origin.geometry.y.iloc[0]],
            ref["origin_xy_2180"],
            rtol=0,
            atol=0.001,
        )
    ):
        raise ValueError("Invalid point mapping or origin")
    totals = aggregate(cells, poi, ref)
    contours = zones(cells)
    out.mkdir()
    cells.to_parquet(out / "cells.parquet", index=False)
    totals.to_csv(out / "coverage.csv", index=False)
    package = out / "accessibility.gpkg"
    layers = {
        "cells": cells,
        "poi": poi[
            [
                "poi_id",
                "category",
                "in_city",
                "point_idx",
                *MODES.values(),
                "best_mode",
                "best_min",
                "time_band",
                "geometry",
            ]
        ],
        "origin": origin,
        "isochrones": contours,
    }
    for key, layer in layers.items():
        layer.to_file(package, layer=key, driver="GPKG", engine="pyogrio", index=False)
    if dict(gpd.list_layers(package)[["name", "geometry_type"]].values).keys() != layers.keys():
        raise ValueError("Incomplete GeoPackage")
    summary = {
        k: ref[k]
        for k in (
            "snapshot",
            "date",
            "start",
            "deadline",
            "origin_idx",
            "access_build",
            "attribution",
        )
    }
    summary.update(
        scenario=str(scenario),
        cells=len(cells),
        poi=len(poi),
        residents=int(cells.population.sum()),
        validated_totals=len(totals),
        bands={str(k): int(v) for k, v in cells.time_band.value_counts().items()},
    )
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", required=True, type=Path)
    args = parser.parse_args()
    area, _ = load_settings(Path.cwd())
    parent = Path("data/reports/accessibility/grid")
    parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=parent) as tmp:
        out = Path(tmp) / "result"
        report = build(args.scenario, Path(area.population), out)
        saved = out.rename(parent / datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ"))
    print(json.dumps(report, indent=2))
    print("Saved", saved)


if __name__ == "__main__":
    main()
