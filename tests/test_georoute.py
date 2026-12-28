from pathlib import Path

import geopandas as gpd
import pytest
from shapely.geometry import box

from transport_analyzer.spatial.georoute import locate, prepare


@pytest.fixture
def sample(tmp_path: Path):
    root = tmp_path / "GeoRoute" / "data" / "processed"
    root.mkdir(parents=True)
    x, y = 5050000, 3050000

    def save(name, gdf):
        gdf.to_crs(4326).to_file(root / (name + ".gpkg"), index=False)

    grid = gpd.GeoDataFrame(
        {
            "grid_id": ["b", "a"],
            "population": [7, 3],
            "demand_id": [2, 1],
            "source_year": [2021, 2021],
        },
        geometry=[box(x + 125, y, x + 250, y + 125), box(x, y, x + 125, y + 125)],
        crs=3035,
    )
    save("population_grid", grid)
    save("demand_points", grid.set_geometry(grid.centroid).iloc[::-1])
    save(
        "study_area",
        gpd.GeoDataFrame(geometry=[box(x - 10, y - 10, x + 126, y + 150)], crs=3035),
    )
    save(
        "analytical_extent",
        gpd.GeoDataFrame(geometry=[box(x - 100, y - 100, x + 500, y + 500)], crs=3035),
    )
    save(
        "poi",
        gpd.GeoDataFrame(
            {"poi_id": ["node_1"], "category": ["park"], "node_id": [999]},
            geometry=[grid.centroid.iloc[1]],
            crs=3035,
        ),
    )
    return root


@pytest.mark.parametrize("derived", [True, False])
def test_export(sample, tmp_path, derived):
    if derived:
        (sample / "demand_points.gpkg").unlink()
    out = tmp_path / "export"
    result = prepare(locate(sample.parents[1]), out)
    assert result["city_residents"] == 3
    assert result["residents"] == 10
    assert result["centroids"] == ("derived" if derived else "provided")
    assert "node_id" not in gpd.read_parquet(out / "poi.parquet")
    assert gpd.read_parquet(out / "demand_points.parquet").geom_type.eq("Point").all()
    assert gpd.read_parquet(out / "population_125m.parquet").geom_type.eq("Polygon").all()


def test_reject_inconsistent_population(sample, tmp_path):
    p = sample / "demand_points.gpkg"
    df = gpd.read_file(p)
    df["population"] = [7, 3]
    df.to_file(p, index=False)
    with pytest.raises(ValueError, match="disagree"):
        prepare(sample, tmp_path / "out")


def test_unknown_source(tmp_path):
    with pytest.raises(ValueError, match="Found 0"):
        locate(tmp_path)
