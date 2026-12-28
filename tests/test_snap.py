import json

import geopandas as gpd
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from transport_analyzer.network.snap import Index, build, metrics, review_lines


@pytest.fixture
def topology(tmp_path):
    nodes = pa.table(
        {
            "node_id": np.arange(4) + 10**10,
            "node_idx": np.arange(4),
            "x": [0, 10, 20, 30],
            "y": [0] * 4,
            "main_wcc": [False, True, True, True],
            "wcc": [1, 0, 0, 0],
        }
    )
    pq.write_table(nodes, tmp_path / "node_topology.parquet")
    meta = {
        "snapshot": "test",
        "gtfs_build": "g",
        "walk_build": "w",
        "nodes": 4,
        "attribution": "test",
    }
    (tmp_path / "summary.json").write_text(json.dumps(meta))
    return tmp_path


def points(x):
    return gpd.GeoDataFrame(
        {"in_city": [True] * len(x)}, geometry=gpd.points_from_xy(x, np.zeros(len(x))), crs=2180
    )


def test_local_tie_and_cutoff(topology):
    frame = points([1, 5, 15, 130, 130.1])
    frame["population"] = [5, 4, 3, 2, 1]
    result, _, _ = Index(topology / "node_topology.parquet").match(frame, 100, 4.8)
    assert result.snap_status.tolist() == ["local", "local", "main", "main", "too_far"]
    assert result.node_idx[:4].tolist() == [0, 0, 1, 3]
    assert result.main_node_id[0] == 10**10 + 1
    assert result.main_extra_m[0] == 8
    assert result.connector_s[0] == pytest.approx(0.75)
    assert pd.isna(result.node_id[4]) and pd.isna(result.connector_s[4])
    assert result.review.tolist() == [True, True, False, True, True]
    report = metrics(result, 100)
    assert report["matched_residents"] == 14
    assert report["local_residents"] == 9
    assert report["unmatched_residents"] == 1


@pytest.mark.parametrize("limit,speed", [(0, 4.8), (10, -1), (np.nan, 1), (10, np.inf)])
def test_bad_parameters(topology, limit, speed):
    with pytest.raises(ValueError):
        Index(topology / "node_topology.parquet").match(points([1]), limit, speed)


def stops(x):
    frame = points(x)
    frame["physical_key"] = np.arange(len(x))
    frame["stop_code"] = "X"
    frame["stop_name"] = "Test"
    frame["has_calls"] = frame.physical_key == 0
    frame["x_m"] = x
    frame["y_m"] = 0
    return frame


def test_empty_review(topology):
    result, near, main = Index(topology / "node_topology.parquet").match(stops([10]), 100, 4.8)
    review_lines(result, near, main, topology / "lines.parquet")
    assert gpd.read_parquet(topology / "lines.parquet").empty


def test_build(topology):
    stops([1, 250]).to_parquet(topology / "stop_proximity.parquet")
    points([3, 205]).assign(demand_id=[1, 2], population=[8, 2]).to_parquet(topology / "demand")
    points([12]).assign(poi_id=[1]).to_parquet(topology / "poi")
    out = topology / "out"
    report = build(
        topology,
        topology / "demand",
        topology / "poi",
        out,
        4.8,
        {"stops": 100, "demand": 150, "poi": 100},
    )
    assert report["called_stops"]["total"] == 1
    assert report["city_demand"]["matched_pct"] == 80
    assert report["poi"]["matched"] == 1
    lines = gpd.read_parquet(out / "stop_review_lines.parquet")
    assert sorted(lines.length) == [1, 9, 220]
    result = gpd.read_parquet(out / "stops.parquet")
    assert result.node_id[0] == 10**10
    assert pd.isna(result.node_idx[1])
    assert result.nearest_wcc_size.tolist() == [1, 3]
