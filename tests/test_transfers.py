import json
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
from scipy.sparse import csr_matrix, save_npz

from transport_analyzer.network.transfers import build, edges, pack
from transport_analyzer.settings import load_settings


@pytest.fixture
def routing():
    return load_settings(Path.cwd())[1]


def points():
    x = [-5.0, 495.0, 496.0, 0.0, 1.0, 2.0]
    return gpd.GeoDataFrame(
        {
            "physical_key": range(1, 7),
            "has_calls": [True] * 5 + [False],
            "x_m": x,
            "y_m": 0.0,
            "node_idx": pd.array([0, 1, 1, 0, None, 0], dtype="Int32"),
            "node_id": pd.array([10, 11, 11, 10, None, 10], dtype="Int64"),
            "connector_m": [5.0, 5.0, 6.0, 0.0, np.nan, 2.0],
            "nearest_wcc": 0,
        },
        geometry=gpd.points_from_xy(x, np.zeros(6)),
        crs=2180,
    )


def test_direction_limit_and_keys(routing):
    graph = csr_matrix([[0.0, 367.5], [0.0, 0.0]])
    frame, stats = edges(points(), graph, routing)
    assert stats["searches"] == 2
    pairs = frame.set_index(["from_stop", "to_stop"])
    assert pairs.loc[(1, 2), "transfer_s"] == 375
    assert (2, 1) not in pairs.index
    assert (1, 3) not in pairs.index
    assert pairs.loc[(2, 3), "walk_s"] == 9
    assert pairs.loc[(2, 3), "transfer_s"] == 120
    arrays = pack(frame, 6)
    assert arrays["indptr"].tolist() == [0, 0, 2, 3, 4, 7, 7, 7]
    assert arrays["to_stop"][:2].tolist() == [2, 4]


def test_empty(routing):
    frame, _ = edges(points().iloc[:1], csr_matrix((2, 2)), routing)
    assert pack(frame, 1)["indptr"].tolist() == [0, 0, 0]


def test_detour(tmp_path, routing):
    top = tmp_path / "topology" / "test"
    top.mkdir(parents=True)
    snap = tmp_path / "snap"
    snap.mkdir()
    meta = {
        "snapshot": "s",
        "gtfs_build": "g",
        "walk_build": "w",
        "topology_build": "test",
        "walking_speed_kmh": 4.8,
        "unique_arcs": 3,
        "attribution": "test",
    }
    for folder in (snap, top):
        (folder / "summary.json").write_text(json.dumps(meta))
    nodes = pd.DataFrame(
        {
            "node_id": [10, 11, 12, 13],
            "node_idx": range(4),
            "wcc": 0,
            "x": [0.0, 490.0, 0.0, 490.0],
            "y": [0.0, 0.0, 200.0, 200.0],
        }
    )
    nodes.to_parquet(top / "node_topology.parquet")
    graph = csr_matrix(([150.0, 367.5, 150.0], ([0, 2, 3], [2, 3, 1])), shape=(4, 4))
    save_npz(top / "walk_seconds.npz", graph)
    points().to_parquet(snap / "stops.parquet", index=False)
    out = tmp_path / "out"
    result = build(tmp_path, snap, out, routing, [1, 2])
    assert result["trace"]["in_graph"] is False
    assert result["trace"]["total_m"] == 900
    assert gpd.read_parquet(out / "trace.parquet").length.tolist() == [900, 500]
    assert result["unsnapped"] == 1
    assert json.loads((out / "summary.json").read_text()) == result
