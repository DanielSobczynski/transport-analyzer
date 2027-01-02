import json

import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import box

from transport_analyzer.accessibility.clusters import analyse, build
from transport_analyzer.accessibility.screening import BUDGETS, summarize


def grid():
    p = gpd.GeoDataFrame(
        {
            "point_idx": range(8),
            "grid_id": list("abcdefgh"),
            "population": [10, 30, 50, 5, 50, 7, 5, 4],
            "area": ["city"] + ["outside_city"] * 7,
        },
        geometry=[
            box(4700000 + x * 125, 3000000 + y * 125, 4700125 + x * 125, 3000125 + y * 125)
            for x, y in [(0, 0), (1, 0), (2, 1), (3, 1), (4, 1), (5, 1), (6, 1), (7, 1)]
        ],
        crs=3035,
    ).to_crs(2180)
    for m in BUDGETS:
        p[f"class_{m}"] = [
            "none",
            "low",
            "low",
            "no_link",
            "moderate",
            "alternative_only",
            "unsnapped",
            "no_link",
        ]
        p[f"hits_{m}"] = [0, 8, 9, 0, 10, 0, 0, 0]
    return p


def test_rook_weighting_and_order():
    p = grid()
    totals, c = analyse(p, 20)
    assert totals.residents.tolist() == [90, 9] * 3
    assert totals.clusters.tolist() == [2, 2] * 3
    row = c.set_index("cluster_id").loc["15_schedule_0"]
    assert (row.cells, row.city_residents, row.outside_residents) == (2, 10, 30)
    assert row.mean_pct == pytest.approx(30)
    assert row.missed_mean == 28
    assert (row.rank_pop, row.rank_gap) == (2, 1)
    assert c[c.kind == "no_link"].mean_pct.isna().all()
    pd.testing.assert_frame_equal(c, analyse(p.iloc[::-1], 20)[1])


def test_empty():
    p = grid()
    for m in BUDGETS:
        p[f"class_{m}"] = "all"
        p[f"hits_{m}"] = 20
    totals, c = analyse(p, 20)
    assert c is None and totals.residents.sum() == 0


def test_validation():
    p = grid()
    p.loc[1, "hits_15"] = 10
    with pytest.raises(ValueError, match="hits"):
        analyse(p, 20)
    p = grid()
    p.loc[1, "geometry"] = p.geometry.iloc[0]
    with pytest.raises(ValueError, match="Overlapping"):
        analyse(p, 20)


def test_build(tmp_path):
    p = grid()
    p.to_file(tmp_path / "screening.gpkg", layer="cells", index=False)
    (tmp_path / "summary.json").write_text(json.dumps({"scenarios": 20}), encoding="utf-8")
    summarize(p).to_csv(tmp_path / "classes.csv", index=False)
    saved = build(tmp_path, tmp_path / "reports")
    c = gpd.read_file(saved / "clusters.gpkg")
    assert len(c) == 12 and c.cluster_id.is_unique
    assert c.crs.to_epsg() == 2180
    assert pd.read_csv(saved / "ranking.csv").residents.sum() == 297
