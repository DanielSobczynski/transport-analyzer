import json
import shutil
import subprocess

import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
from shapely import box

from transport_analyzer.accessibility.export import build


def sample(root, name="a", offset=0):
    grid = root / name
    grid.mkdir()
    x, y = 564138, 241396
    cells = gpd.GeoDataFrame(
        {
            "grid_id": [1, 2, 3],
            "source_year": 2021,
            "point_idx": [0, 1, 2],
            "population": [10, 20, 30],
            "in_city": [True, True, False],
            "walk_s": pd.array([0, 1800, None], dtype="Int32"),
            "transit_s": pd.array([None, 900 + offset, None], dtype="Int32"),
            "best_s": pd.array([0, 900 + offset, None], dtype="Int32"),
            "best_mode": ["walk", "transit", "unreached"],
        },
        geometry=[box(x + 125 * i, y, x + 125 * i + 125, y + 125) for i in range(3)],
        crs=2180,
    )
    cells.iloc[::-1].to_parquet(grid / "cells.parquet", index=False)
    pkg = grid / "accessibility.gpkg"
    origin = cells.iloc[:1].set_geometry(cells.centroid.iloc[:1])
    origin.to_file(pkg, layer="origin", index=False)
    poi = origin.assign(
        point_idx=3, category="pharmacy", poi_id="a", walk_s=35, best_s=35, in_city=True
    )
    poi.to_file(pkg, layer="poi", index=False)
    city = root / "city.gpkg"
    if not city.exists():
        cells.iloc[:2].to_file(city, index=False)
    meta = {
        "snapshot": "test",
        "access_build": "a",
        "origin_idx": 0,
        "start": "07:30:00",
        "deadline": "09:30:00",
        "date": "2026-12-25",
        "attribution": "Test",
        "poi": 1,
        "cells": 3,
        "residents": 60,
    }
    (grid / "summary.json").write_text(json.dumps(meta), encoding="utf-8")
    rows = []
    for mode, col in (
        ("combined", "best_s"),
        ("walk_only", "walk_s"),
        ("via_transit", "transit_s"),
    ):
        for m in (15, 30, 45, 60):
            c = cells[cells[col] <= m * 60]
            amount = int(c.population.sum())
            n = int(mode != "via_transit")
            rows.append(
                {
                    "mode": mode,
                    "minutes": m,
                    "cells": len(c),
                    "residents": amount,
                    "city_residents": amount,
                    "poi": n,
                    "city_poi": n,
                }
            )
    pd.DataFrame(rows).to_csv(grid / "coverage.csv", index=False)
    return grid


def test_catalog(tmp_path):
    out = tmp_path / "data"
    catalog = build([sample(tmp_path), sample(tmp_path, "b", 1)], tmp_path / "city.gpkg", out)
    assert len(list(out.glob("*.geojson"))) == 3
    assert len(catalog["scenarios"]) == 2
    raw = out / catalog["scenarios"][0]["times"]["file"]
    assert np.fromfile(raw, dtype="<u2").tolist() == [
        0,
        65535,
        1800,
        900,
        65535,
        65535,
        35,
        65535,
    ]
    features = json.loads((out / catalog["layers"]["cells"]["file"]).read_bytes())["features"]
    assert [f["id"] for f in features] == [0, 1, 2]
    assert 19 < features[0]["geometry"]["coordinates"][0][0][0] < 21
    if shutil.which("node"):
        subprocess.run(["node", "web/verify.mjs", str(out)], check=True)


def test_atomic_failure(tmp_path):
    a = sample(tmp_path)
    b = sample(tmp_path, "b")
    out = tmp_path / "data"
    build([a], tmp_path / "city.gpkg", out)
    before = (out / "manifest.json").read_bytes()
    path = b / "cells.parquet"
    cells = gpd.read_parquet(path)
    cells["grid_id"] += 10
    cells.to_parquet(path)
    with pytest.raises(ValueError, match="Incompatible"):
        build([a, b], tmp_path / "city.gpkg", out)
    assert (out / "manifest.json").read_bytes() == before


def test_bad_count(tmp_path):
    grid = sample(tmp_path)
    path = grid / "coverage.csv"
    table = pd.read_csv(path)
    table.loc[0, "poi"] = 13
    table.to_csv(path, index=False)
    with pytest.raises(ValueError, match="Coverage"):
        build([grid], tmp_path / "city.gpkg", tmp_path / "data")
