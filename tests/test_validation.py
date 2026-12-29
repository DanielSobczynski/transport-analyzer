import json

import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
from scipy.sparse import csr_matrix, save_npz
from shapely import LineString, box

from transport_analyzer.accessibility.validation import (
    build,
    crossings,
    neighbours,
    river_lines,
)


def grid():
    shapes = [box(4700000 + i * 125, 3000000, 4700125 + i * 125, 3000125) for i in range(5)]
    return gpd.GeoDataFrame(
        {
            "point_idx": range(5),
            "grid_id": range(5),
            "source_year": 2021,
            "population": 10,
            "in_city": True,
            "snap_status": ["main", "main", "main", "local", "too_far"],
            "best_s": pd.array([0, 600, None, None, None], dtype="Int32"),
            "walk_s": [0, 600, None, None, None],
            "transit_s": [None] * 5,
            "best_mode": ["walk", "walk", "unreached", "unreached", "unreached"],
        },
        geometry=shapes,
        crs=3035,
    ).to_crs(2180)


def test_neighbors():
    g = grid()
    links, n = neighbours(g, 600)
    assert n == 4 and links.kind.tolist() == ["time_jump", "reach_edge"]
    assert neighbours(g.iloc[[0, 2]], 600)[0].empty
    with pytest.raises(ValueError):
        neighbours(g, 0)


def test_audit(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    g = grid()
    g.to_parquet("cells.parquet")
    p = g.set_geometry(g.centroid).assign(
        node_idx=[0, 1, 2, 3, None], connector_s=0, nearest_m=0, nearest_wcc=[0, 0, 0, 1, 0]
    )
    p.to_parquet("demand.parquet")
    info = {
        "scenario": ".",
        "start": "07:30:00",
        "deadline": "08:30:00",
        "origin_idx": 0,
        "snapshot": "a",
        "date": "2026-12-25",
        "access_build": "a",
        "cells": 5,
        "residents": 50,
        "topology_build": "t",
        "attribution": "test",
    }
    (tmp_path / "summary.json").write_text(json.dumps(info), encoding="utf-8")
    (tmp_path / "coverage.csv").write_text("mode,minutes\n", encoding="utf-8")
    top = tmp_path / "data/processed/topology/t"
    top.mkdir(parents=True)
    graph = csr_matrix(([600.0, 4000.0], ([0, 1], [1, 2])), shape=(4, 4))
    save_npz(top / "walk_seconds.npz", graph)
    out = tmp_path / "out"
    result = build(tmp_path, out, 600, None, [])
    assert result["unreached_residents"] == 30
    f = gpd.read_file(out / "validation.gpkg", layer="diagnostics")
    assert f.walk_check.tolist() == [
        "within_window",
        "within_window",
        "over_horizon",
        "different_wcc",
        "unsnapped",
    ]
    assert f.full_walk_s.iloc[2] == 4600 and np.isnan(f.full_walk_s.iloc[3])
    graph.data[0] = 599
    save_npz(top / "walk_seconds.npz", graph)
    with pytest.raises(ValueError, match="Dijkstra"):
        build(tmp_path, tmp_path / "bad", 600, None, [])


def test_river(tmp_path):
    osm = tmp_path / "test.osm"
    osm.write_text(
        '<osm version="0.6"><node id="1" lat="50" lon="20"/><node id="2" lat="50.01" lon="20"/><way id="3"><nd ref="1"/><nd ref="2"/><tag k="waterway" v="river"/><tag k="name" v="Wisła"/></way></osm>',
        encoding="utf-8",
    )
    river = river_lines(osm)
    x, y = river.centroid.coords[0]
    line = LineString([(x - 5, y), (x + 5, y)])
    edges = gpd.GeoDataFrame(
        {
            "way_id": [1, 1, 2],
            "segment": 0,
            "highway": "footway",
            "bridge": ["yes", "yes", None],
            "tunnel": None,
        },
        geometry=[line] * 3,
        crs=2180,
    )
    path = tmp_path / "edges.parquet"
    edges.to_parquet(path)
    assert crossings(path, river).check.tolist() == ["tagged", "inspect"]
