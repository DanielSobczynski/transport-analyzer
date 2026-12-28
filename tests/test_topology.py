import json

import geopandas as gpd
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from scipy.sparse import load_npz

from transport_analyzer.network.topology import adjacency, audit, describe


def test_parallel_and_one_way():
    ids = np.arange(4) + 10**10
    edges = pa.table(
        {
            "u": ids[[0, 0, 1, 1]],
            "v": ids[[1, 1, 0, 2]],
            "length_m": [8, 4, 4, 4],
            "walk_s": [6, 3, 3, 3],
        }
    )
    graph, stats = adjacency(ids, edges, 4.8)
    fields, report = describe(graph)
    assert graph[0, 1] == 3
    assert graph[2, 1] == 0
    assert stats["parallel_pairs"] == stats["extra_parallel_edges"] == 1
    assert report["wcc"]["top5"] == [3, 1]
    assert report["scc"]["top5"] == [2, 1, 1]
    assert fields["degree"].tolist() == [1, 2, 1, 0]
    assert report["dead_ends"] == 2
    assert report["isolates"] == 1


@pytest.mark.parametrize(
    "target,cost", [(1, 3), (2, 3), (5, 3), (3, 0), (3, np.nan), (3, np.inf), (3, 4)]
)
def test_invalid_edge(target, cost):
    edges = pa.table({"u": [1], "v": [target], "length_m": [4], "walk_s": [cost]})
    with pytest.raises(ValueError):
        adjacency(np.array([1, 3]), edges, 4.8)


def test_audit(tmp_path):
    out = tmp_path / "result"
    x = [400, 0, 10, 20, 410]
    nodes = gpd.GeoDataFrame(
        {"node_id": [4, 1, 2, 3, 5], "x": x, "y": 0},
        geometry=gpd.points_from_xy(x, [0] * 5),
        crs=2180,
    )
    nodes.to_parquet(tmp_path / "nodes.parquet", index=False)
    pq.write_table(
        pa.table({"u": [1, 2, 4], "v": [2, 3, 5], "length_m": [10] * 3, "walk_s": [7.5] * 3}),
        tmp_path / "edges.parquet",
    )
    meta = {"nodes": 5, "directed_edges": 3, "walking_speed_kmh": 4.8, "attribution": "test"}
    (tmp_path / "summary.json").write_text(json.dumps(meta))
    stops = gpd.GeoDataFrame(
        {"physical_key": [1, 2], "x_m": [401, 999], "y_m": [0, 0]},
        geometry=gpd.points_from_xy([401, 999], [0, 0]),
        crs=2180,
    )
    stops.to_parquet(tmp_path / "physical_stops.parquet", index=False)
    pq.write_table(
        pa.table({"physical_key": [1, 1, 2], "has_calls": [True, True, False]}),
        tmp_path / "source_stops.parquet",
    )
    report = audit(tmp_path, tmp_path, out)
    assert json.loads((out / "summary.json").read_text()) == report
    assert report["proximity"]["with_calls"] == 1
    assert report["proximity"]["called_over_100m"] == 0
    assert report["proximity"]["called_over_100m_from_main"] == 1
    result = gpd.read_parquet(out / "node_topology.parquet")
    assert result.crs.to_epsg() == 2180
    assert result.node_idx.tolist() == list(range(5))
    assert result.node_id.tolist() == [1, 2, 3, 4, 5]
    assert load_npz(out / "walk_seconds.npz")[3, 4] == 7.5
    stop = gpd.read_parquet(out / "stop_proximity.parquet").iloc[0]
    assert stop.nearest_id == 4
    assert stop.main_wcc_m == 381
