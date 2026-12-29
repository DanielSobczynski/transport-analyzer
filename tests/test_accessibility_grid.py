import json

import geopandas as gpd
import pandas as pd
import pytest
from shapely import box

from transport_analyzer.accessibility.grid import build, classify, spatial_join, zones


def fixture_data():
    times = [0, 900, 901, 1800, 2700, 3600, 3601, None]
    grid = gpd.GeoDataFrame(
        {
            "grid_id": range(8),
            "population": 10,
            "in_city": True,
            "demand_id": range(8),
            "source_year": 2021,
        },
        geometry=[box(i * 125, 0, (i + 1) * 125, 125) for i in range(8)],
        crs=2180,
    )
    demand = grid.set_geometry(grid.centroid).assign(
        point_idx=range(8),
        best_s=pd.array(times, dtype="Int32"),
        walk_s=pd.array(times, dtype="Int32"),
        transit_s=pd.array([None] * 8, dtype="Int32"),
        best_mode=["walk"] * 7 + ["unreached"],
        is_origin=[True] + [False] * 7,
        snap_status="main",
    )
    return grid, demand


def test_thresholds_and_join():
    grid, demand = fixture_data()
    cells = spatial_join(grid, classify(demand.iloc[::-1], 7200))
    assert cells.time_band.tolist() == [
        "00-15",
        "00-15",
        "15-30",
        "15-30",
        "30-45",
        "45-60",
        ">60",
        "unreached",
    ]
    z = zones(cells)
    assert z.cells.tolist() == [2, 4, 5, 6]
    assert z.area.tolist() == [125**2 * n for n in (2, 4, 5, 6)]


@pytest.mark.parametrize("error", ["duplicate", "missing", "population", "geometry", "crs"])
def test_mismatched_data(error):
    grid, demand = fixture_data()
    if error == "duplicate":
        grid.loc[0, "grid_id"] = 1
    elif error == "missing":
        grid = grid.iloc[1:]
    elif error == "population":
        demand.loc[0, "population"] = 20
    elif error == "geometry":
        demand.geometry = demand.translate(xoff=100)
    else:
        grid = grid.to_crs(4326)
    with pytest.raises(ValueError):
        spatial_join(grid, classify(demand, 7200))


def test_inconsistent_times():
    _, demand = fixture_data()
    with pytest.raises(ValueError, match="durations"):
        classify(demand, 3600)
    demand.loc[2, "transit_s"] = 5
    with pytest.raises(ValueError, match="optimal"):
        classify(demand, 7200)


def test_export(tmp_path):
    grid, demand = fixture_data()
    poi = demand.iloc[[1]].assign(point_idx=8, poi_id="abc", category="shop")
    for name, frame in (("grid", grid), ("demand", demand), ("poi", poi)):
        frame.to_parquet(tmp_path / f"{name}.parquet", index=False)
    ref = {
        "snapshot": "test",
        "date": "2026-12-25",
        "start": "07:30:00",
        "deadline": "09:30:00",
        "origin_idx": 0,
        "origin_xy_2180": [62.5, 62.5],
        "access_build": "a",
        "attribution": "Test",
    }
    for mode in ("walk_only", "via_transit", "combined"):
        ref[mode] = {}
        for m, n in zip([15, 30, 45, 60], [2, 4, 5, 6], strict=True):
            count = int(mode != "via_transit")
            ref[mode][str(m)] = {
                "residents": 10 * n * count,
                "city_residents": 10 * n * count,
                "poi": count,
                "city_poi": count,
            }
    path = tmp_path / "summary.json"
    path.write_text(json.dumps(ref), encoding="utf-8")
    out = tmp_path / "out"
    assert build(tmp_path, tmp_path / "grid.parquet", out)["validated_totals"] == 12
    gpkg = out / "accessibility.gpkg"
    for layer, n in (("cells", 8), ("poi", 1), ("origin", 1), ("isochrones", 4)):
        data = gpd.read_file(gpkg, layer=layer)
        assert len(data) == n and data.crs.to_epsg() == 2180
    assert gpd.read_file(gpkg, layer="cells").best_s.isna().sum() == 1
    assert len(pd.read_csv(out / "coverage.csv")) == 12
    ref["combined"]["60"]["residents"] = 1
    path.write_text(json.dumps(ref), encoding="utf-8")
    with pytest.raises(ValueError, match="totals"):
        build(tmp_path, tmp_path / "grid.parquet", out)
