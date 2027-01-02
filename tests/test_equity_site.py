import json

import geopandas as gpd
import pytest
from shapely.geometry import box

from transport_analyzer.accessibility.equity_site import pack


def example():
    p = gpd.GeoDataFrame(
        {
            "point_idx": [0, 1, 2],
            "population": [20, 30, 40],
            "area": ["city", "outside_city", "outside_city"],
            "in_city": [True, False, False],
        },
        geometry=[box(560000 + i * 125, 240000, 560125 + i * 125, 240125) for i in range(3)],
        crs=2180,
    )
    rows = []
    for m in (5, 10, 15):
        p[f"sample_{m}"] = ["all", "some", "no_link"]
        p[f"class_{m}"] = ["all", "low", "no_link"]
        p[f"hits_{m}"] = [4, 1, 0]
        for i, k in [(1, "schedule"), (2, "no_link")]:
            rows.append(
                {
                    "cluster_id": f"{m}_{k}_{i}",
                    "minutes": m,
                    "kind": k,
                    "residents": p.population[i],
                    "geometry": p.geometry[i],
                    "rank_pop": 1,
                    "edge_pct": 0,
                    "strict_pct": 0,
                    "mean_pct": 25,
                    "cells": 1,
                    "queen_residents": p.population[i],
                }
            )
    audit = gpd.GeoDataFrame(rows, crs=2180)
    features = json.loads(p.to_crs(4326).to_json())["features"]
    for i, f in enumerate(features):
        f["id"] = i
    return (
        p,
        audit,
        {
            "scenarios": 4,
            "days": {"weekday": "2026-12-22"},
            "starts": ["06:30:00", "07:30:00", "12:00:00", "16:30:00"],
        },
        features,
    )


def test_equity_payload():
    p, a, meta, f = example()
    data = pack(p.iloc[::-1], a, meta, f)
    json.dumps(data, allow_nan=False)
    assert data[15]["metrics"]["outside_city"]["mean_pct"] == pytest.approx(750 / 70)
    assert data[15]["clusters"][0]["ids"] == [1]
    assert data[5]["clusters"][1]["strict"] is None


def test_mismatched_inputs():
    p, a, meta, f = example()
    with pytest.raises(ValueError, match="grid mismatch"):
        pack(p, a, meta, f[::-1])
    with pytest.raises(ValueError, match="membership"):
        pack(p, a.iloc[1:], meta, f)
