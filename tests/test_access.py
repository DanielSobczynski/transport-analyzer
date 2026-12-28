import json
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
from scipy.sparse import csr_matrix, save_npz

from transport_analyzer.network.access import build, links, validate
from transport_analyzer.settings import load_settings


def test_directed_access_and_sensitivity(tmp_path):
    topo = tmp_path / "topology" / "t"
    snap = tmp_path / "snapping" / "s"
    transfer = tmp_path / "transfer"
    meta = {
        "snapshot": "x",
        "gtfs_build": "g",
        "walk_build": "w",
        "topology_build": "t",
        "snap_build": "s",
        "unique_arcs": 1,
        "walking_speed_kmh": 4.8,
        "limits_m": {"demand": 150, "poi": 100},
        "stops": {"total": 3},
        "called_stops": 1,
        "attribution": "test",
    }
    for folder in (topo, snap, transfer):
        folder.mkdir(parents=True)
        (folder / "summary.json").write_text(json.dumps(meta))
    nodes = pd.DataFrame(
        {
            "node_id": [10, 11, 12],
            "node_idx": [0, 1, 2],
            "x": [0, 1190, -2],
            "y": 0,
            "main_wcc": [True, True, False],
        }
    )
    nodes.to_parquet(topo / "node_topology.parquet")
    save_npz(topo / "walk_seconds.npz", csr_matrix(([892.5], ([0], [1])), shape=(3, 3)))
    stops = gpd.GeoDataFrame(
        {
            "physical_key": [2],
            "node_id": [11],
            "node_idx": [1],
            "connector_m": [5.0],
            "has_calls": [True],
        },
        geometry=gpd.points_from_xy([1195], [0]),
        crs=2180,
    )
    stops.to_parquet(transfer / "transfer_stops.parquet")
    frame = gpd.GeoDataFrame(
        {
            "node_idx": pd.array([0, 2, None, 0], dtype="Int32"),
            "node_id": pd.array([10, 12, None, 10], dtype="Int64"),
            "connector_m": [5.0, 0.0, np.nan, 6.0],
            "main_node_id": [10] * 4,
            "main_wcc_m": [5.0, 2.0, 200.0, 6.0],
            "snap_status": ["main", "local", "too_far", "main"],
            "in_city": [True, True, False, True],
            "population": [40, 20, 10, 5],
        },
        geometry=gpd.points_from_xy([-5, -2, -200, -6], [0] * 4),
        crs=2180,
    )
    frame.to_parquet(snap / "demand.parquet")
    stops.assign(snap_status="main", main_node_id=11, main_wcc_m=5.0, in_city=True).to_parquet(
        snap / "poi.parquet"
    )
    out = tmp_path / "out"
    result = build(tmp_path, transfer, out, load_settings(Path.cwd())[1])
    assert result["access"]["links"] == 2
    assert result["egress"]["links"] == 1
    stats = result["access"]["demand"]
    assert stats["alternative_only_residents"] == 20
    assert stats["no_link_residents"] == 25
    assert stats["unsnapped_residents"] == 10
    assert stats["reached_residents"] == 40
    assert result["egress"]["city_demand"]["residents"] == 65
    with np.load(out / "access.npz") as a:
        assert a["indptr"].tolist() == [0, 1, 1, 1, 1, 2]
        assert a["indices"].tolist() == [2, 2]
        assert a["walk_s"].tolist() == [900, 8]
    with np.load(out / "egress.npz") as e:
        assert e["indptr"].tolist() == [0, 0, 0, 1, 1]
        assert e["indices"].tolist() == [4]
    assert gpd.read_parquet(out / "demand.parquet").access_alt_s[1] == 898
    assert json.loads((out / "summary.json").read_text()) == result


def test_invalid_connector():
    point = gpd.GeoDataFrame(
        {"node_idx": [0], "node_id": [7], "connector_m": [9.0]},
        geometry=gpd.points_from_xy([0], [0]),
        crs=2180,
    )
    with pytest.raises(ValueError, match="Connector"):
        validate(point, pd.DataFrame({"node_id": [7], "x": [0], "y": [0]}))


def test_unattached():
    points = pd.DataFrame(columns=["point_idx", "alternative", "node_idx", "connector_m"])
    stops = pd.DataFrame({"node_idx": pd.array([None], dtype="Int32")})
    assert links(csr_matrix((1, 1)), np.zeros((1, 2)), points, stops, 1200, 4.8).empty
