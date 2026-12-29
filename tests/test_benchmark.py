from types import SimpleNamespace

import geopandas as gpd
import numpy as np
import pytest
from scipy.sparse import csr_matrix

from transport_analyzer.routing.benchmark import measure, reference_labels, stats, validate


def test_stats():
    assert stats([1, 2, 3]) == pytest.approx({"median_ms": 2, "p95_ms": 2.9, "std_ms": 1})


def test_invalid_labels():
    with pytest.raises(ValueError, match="travel times"):
        validate(np.array([[0, np.inf, 0], [8, 6, 8]]), {}, 0)


def test_reference_geometry(tmp_path):
    points = gpd.GeoDataFrame(
        {"point_idx": [0, 1], "walk_s": [0, None], "transit_s": [None, 4], "best_s": [0, 4]},
        geometry=gpd.points_from_xy([0, 5], [0, 1]),
        crs=2180,
    )
    points.iloc[:1].to_parquet(tmp_path / "demand.parquet")
    points.iloc[1:].to_parquet(tmp_path / "poi.parquet")
    points = points.set_index("point_idx")
    assert reference_labels(tmp_path, points).tolist() == [[0, np.inf, 0], [np.inf, 4, 4]]
    points.geometry = points.translate(1, 0)
    with pytest.raises(ValueError, match="geometry"):
        reference_labels(tmp_path, points)


def test_repeated_scan():
    points = gpd.GeoDataFrame(
        {
            "point_idx": [0, 1],
            "in_city": [True, True],
            "node_idx": [0, 1],
            "connector_s": [0.0, 0.0],
        },
        geometry=gpd.points_from_xy([0, 1], [0, 0]),
        crs=2180,
    )
    data = SimpleNamespace(
        meta={"start_s": 0, "end_s": 900},
        points=points,
        access=([0, 1, 1], [1], [2]),
        egress=([0, 0, 0, 1], np.array([1]), np.array([4])),
        rows=[(2, 896, 1, 2, 0, 0, 0)],
        paths={},
        graph=csr_matrix((2, 2)),
        frames={"demand": points.iloc[:1].assign(population=20), "poi": points.iloc[1:]},
    )
    config = SimpleNamespace(max_journey_min=15, thresholds_min=[15], min_transfer_s=120)
    counts = {"residents": 20, "city_residents": 20, "poi": 1, "city_poi": 1}
    ref = {
        "policy": "driver",
        "origin_idx": 0,
        "initial_stops": 1,
        "alighting_keys": 1,
        "reachable_instances": 1,
        "combined": {"15": counts},
        "via_transit": {"15": {**counts, "residents": 0, "city_residents": 0}},
        "walk_only": {"15": {**counts, "poi": 0, "city_poi": 0}},
    }
    expected = np.array([[0, np.inf, 0], [np.inf, 900, 900]])
    args = (data, {"A": (0, 0)}, config, ref)
    samples, summary, _ = measure(*args, expected, 2)
    assert samples.iteration.tolist() == [1, 2]
    assert len(summary) == 6
    with pytest.raises(ValueError, match="Reference"):
        measure(*args, expected + 1, 2)
    with pytest.raises(ValueError, match="repeats"):
        measure(*args, expected, 1)
