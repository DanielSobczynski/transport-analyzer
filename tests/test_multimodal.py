import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
from scipy.sparse import csr_matrix

from transport_analyzer.routing.multimodal import (
    load_links,
    origin_point,
    summarize,
    transit_times,
    walking_times,
)


def test_only_legal_alighting_can_start_egress():
    access = (np.array([0, 2, 2]), np.array([1, 2]), np.array([5, 10]))
    egress = (np.array([0, 0, 0, 1, 2]), np.array([1, 1]), np.array([4, 1]))
    rows = [(105, 120, 1, 2, 0, 0, 0), (120, 125, 2, 3, 0, 1, 0)]
    times, initial, alight, count = transit_times(
        0, access, egress, rows, {}, 100, 124, 120, "driver"
    )
    assert initial == {1: 105, 2: 110}
    assert alight == {2: 120}
    assert count == 1 and times.tolist() == [np.inf, 24]
    assert np.isinf(
        transit_times(0, access, egress, rows, {}, 100, 123, 120, "driver")[0]
    ).all()
    assert np.isinf(transit_times(0, access, egress, [], {}, 100, 125, 120, "driver")[0]).all()


def test_access_and_transfer_then_egress():
    a = (np.array([0, 1, 1]), np.array([1]), np.array([2]))
    e = (np.array([0, 0, 0, 0, 1]), np.array([1]), np.array([8]))
    rows = [(2, 20, 1, 2, 0, 0, 0), (140, 160, 4, 3, 1, 0, 0)]
    for walk, expected in [(95, 168), (121, np.inf)]:
        result = transit_times(0, a, e, rows, {2: [(4, walk)]}, 0, 180, 120, "driver")
        assert result[0][1] == expected


def test_direct_walk():
    graph = csr_matrix([[0.0, 10.0], [0.0, 0.0]])
    points = pd.DataFrame({"node_idx": [0, 1, None], "connector_s": [0.3, 0.5, None]})
    assert walking_times(points, 0, graph, 11).tolist() == [0, 11, np.inf]
    assert walking_times(points, 1, graph, 11).tolist() == [np.inf, 0, np.inf]
    assert walking_times(points, 2, graph, 11).tolist() == [np.inf, np.inf, 0]


def test_point_selection_and_counting():
    cells = gpd.GeoDataFrame(
        {"point_idx": [0, 1, 2], "population": [0, 10, 30], "in_city": [True, True, False]},
        geometry=gpd.points_from_xy([0, 1, 2], [0] * 3),
        crs=2180,
    )
    stops = cells.iloc[:1].assign(stop_code="x")
    assert origin_point(cells, stops, "x") == (1, 1.0)
    stats = summarize(
        {"demand": cells, "poi": cells.iloc[:1].assign(point_idx=3)},
        np.array([0, 900, 901, 10]),
        [15],
    )
    assert stats["15"] == {"residents": 10, "city_residents": 10, "poi": 1, "city_poi": 1}


def test_bad_index(tmp_path):
    p = tmp_path / "a.npz"
    np.savez(p, indptr=[0, 1], indices=[2], walk_s=[0])
    with pytest.raises(ValueError):
        load_links(p, 1, 0, 2, 1)
