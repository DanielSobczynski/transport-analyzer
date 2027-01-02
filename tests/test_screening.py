import json
from xml.etree import ElementTree as ET

import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import box

from transport_analyzer.accessibility.screening import (
    BANDS,
    BUDGETS,
    build,
    classify,
    join_grid,
    summarize,
)


@pytest.fixture
def example():
    counts = [
        22310,
        11116,
        11341,
        13975,
        12945,
        12483,
        15299,
        15921,
        17811,
        12005,
        8977,
        11518,
        7453,
        6074,
        9736,
        2642,
        5274,
        10549,
        2231,
        2303,
        29051,
        113674,
        6280,
        550,
    ]
    grid = gpd.GeoDataFrame(
        {"grid_id": range(24), "population": counts, "in_city": False},
        geometry=[box(i * 125, 0, i * 125 + 125, 125) for i in range(24)],
        crs=2180,
    )
    p = gpd.GeoDataFrame(
        {"point_idx": range(24), "population": counts, "area": "outside_city"},
        geometry=grid.centroid,
    )
    for m in BUDGETS:
        errors = ["no_link", "alternative_only", "unsnapped"]
        p[f"hits_{m}"] = [*range(21), 0, 0, 0]
        p[f"status_{m}"] = ["covered"] * 21 + errors
        p[f"sample_{m}"] = ["none"] + ["some"] * 19 + ["all"] + errors
    return p, grid


def test_thresholds(example):
    q = classify(example[0], 20)
    assert q.class_15.iloc[[0, 1, 5, 10, 15, 20, 21, 22, 23]].tolist() == list(BANDS)
    assert q.pct_15.iloc[0] == 0 and q.pct_15.tail(3).isna().all()
    table = summarize(q)
    assert table.residents.tail(9).tolist() == [
        22310,
        49377,
        73519,
        43758,
        22999,
        29051,
        113674,
        6280,
        550,
    ]


def test_grid_order(example):
    p, grid = example
    assert join_grid(p.iloc[::-1], grid).point_idx.tolist() == list(range(24))


def test_wrong_grid(example):
    p, grid = example
    grid.loc[0, "population"] = 999
    with pytest.raises(ValueError, match="attributes"):
        join_grid(p, grid)


def test_build(example, tmp_path):
    p, grid = example
    p.to_file(tmp_path / "persistence.gpkg", layer="demand", index=False)
    grid.to_parquet(tmp_path / "grid.parquet")
    starts = [f"{i:02}:00:00" for i in range(20)]
    meta = {"scenarios": 20, "days": {"test": "2026-12-25"}, "starts": starts}
    (tmp_path / "summary.json").write_text(json.dumps(meta))
    rows = []
    for area in ["city", "outside_city", "study_area"]:
        for m in BUDGETS:
            for i, start in enumerate(starts):
                mask = area != "city"
                rows.append(
                    {
                        "area": area,
                        "minutes": m,
                        "date": "2026-12-25",
                        "day": "test",
                        "start": start,
                        "residents": 361518 * mask,
                        "walk_covered": 241014 * mask,
                        "boardable": p.population[p.hits_15 > i].sum() * mask,
                    }
                )
    pd.DataFrame(rows).to_csv(tmp_path / "comparison.csv", index=False)
    out = build(tmp_path, tmp_path / "grid.parquet", tmp_path / "reports")
    assert len(gpd.read_file(out / "screening.gpkg")) == 24
    assert len(pd.read_csv(out / "classes.csv")) == 81
    assert pd.read_csv(out / "equity.csv").iloc[-1].gini_walk == pytest.approx(0.408232)
    for m in BUDGETS:
        renderer = ET.parse(out / f"screening_{m}.qml").find("renderer-v2")
        assert renderer.get("attr") == f"class_{m}"
        assert len(renderer.findall("categories/category")) == len(BANDS)
