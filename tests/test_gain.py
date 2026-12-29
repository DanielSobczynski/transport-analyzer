import json
from xml.etree import ElementTree

import geopandas as gpd
import pandas as pd
import pytest
from shapely import box

from transport_analyzer.accessibility.gain import BANDS, build, gains


def test_edges():
    times = [0, 1, 600, 601, 1200, 1201, 1800, 1801, None, None]
    frame = pd.DataFrame({"walk_s": pd.array(times, dtype="Int32"), "best_s": [0] * 9 + [None]})
    result = gains(frame)
    assert result.gain_band.tolist() == [BANDS[i] for i in [0, 1, 1, 2, 2, 3, 3, 4, 5, 6]]
    assert result.saved_s.isna().sum() == 2
    assert result.new_15.tolist() == [False] * 4 + [True] * 5 + [False]


def test_budget_differs_from_horizon():
    frame = pd.DataFrame(
        {"walk_s": [4500, 3600, None, None], "best_s": [2700, 3600, 3600, None]}
    )
    result = gains(frame)
    assert result.new_60.tolist() == [True, False, True, False]
    assert result.saved_s.iloc[0] == 1800
    assert pd.isna(result.saved_s.iloc[2])


def test_style():
    root = ElementTree.parse("styles/transit_gain.qml")
    assert [c.attrib["value"] for c in root.findall(".//category")] == list(BANDS)


def test_invalid():
    with pytest.raises(ValueError, match="Negative"):
        gains(pd.DataFrame({"walk_s": [1], "best_s": [2]}))


def test_grid_export(tmp_path):
    cells = gpd.GeoDataFrame(
        {
            "grid_id": range(4),
            "point_idx": range(4),
            "source_year": 2021,
            "population": [10, 30, 50, 5],
            "in_city": [True, True, False, False],
            "walk_s": pd.array([0, 4500, None, None], dtype="Int32"),
            "transit_s": [None, 2700, 3600, None],
            "best_s": [0, 2700, 3600, None],
            "best_mode": ["walk", "transit", "transit", "unreached"],
        },
        geometry=[box(i, 0, i + 1, 1) for i in range(4)],
        crs=2180,
    )
    cells.to_parquet(tmp_path / "cells.parquet")
    meta = {"start": "07:30:00", "deadline": "09:30:00", "cells": 4, "residents": 95}
    (tmp_path / "summary.json").write_text(json.dumps(meta), encoding="utf-8")
    rows = []
    for m in (15, 30, 45, 60):
        city = 30 if m >= 45 else 0
        total = city + (50 if m == 60 else 0)
        for mode, a, b in [
            ("walk_only", 10, 10),
            ("via_transit", city, total),
            ("combined", city + 10, total + 10),
        ]:
            rows.append({"mode": mode, "minutes": m, "city_residents": a, "residents": b})
    path = tmp_path / "coverage.csv"
    pd.DataFrame(rows).to_csv(path, index=False)
    out = tmp_path / "results"
    table = build(tmp_path, out)
    row = table.query("area=='extent' and minutes==60").iloc[0]
    assert row.weighted_saved_min == 22.5 and row.comparable_residents == 40
    assert row.extra_residents == 80 and row.transit_only_residents == 50
    assert table.loc[table.area == "outside_city", "weighted_saved_min"].isna().all()
    assert gpd.read_file(out / "gain.gpkg").saved_s.isna().sum() == 2
    assert gpd.read_parquet(out / "gain.parquet").new_60.sum() == 2
    rows[0]["residents"] = 100
    pd.DataFrame(rows).to_csv(path, index=False)
    with pytest.raises(ValueError, match="Coverage"):
        build(tmp_path, tmp_path / "bad")
