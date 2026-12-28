from types import SimpleNamespace

import pandas as pd
import pytest
from scipy.sparse import csr_matrix
from shapely.geometry import Point

from transport_analyzer.network.reconcile import classify, compare


def stop(i):
    return SimpleNamespace(
        stop_code="001-01",
        stop_uid=str(i),
        node_idx=i,
        nearest_wcc=1,
        connector_m=2.5,
        geometry=Point(i, 0),
        feed=str(i),
        stop_name="Test",
        review=False,
    )


def test_directions_and_connectors():
    graph = csr_matrix([[0.0, 6.0], [9.0, 0.0]])
    row = compare(stop(0), stop(1), graph, 4.8, 17)
    assert row["ab_m"] == pytest.approx(13)
    assert row["ba_m"] == pytest.approx(17)
    assert row["relation"] == "walkable_both"
    row = compare(stop(0), stop(1), graph, 4.8, 16)
    assert row["ba_m"] is None
    assert row["relation"] == "outside_budget_or_unreachable"


def test_one_way_and_missing():
    a, b = stop(0), stop(1)
    row = compare(a, b, csr_matrix([[0.0, 1.0], [0.0, 0.0]]), 4.8, 500)
    assert row["ab_m"] is not None and row["ba_m"] is None
    b.nearest_wcc = 2
    assert compare(a, b, None, 4.8, 500)["relation"] == "different_wcc"
    b.node_idx = pd.NA
    assert compare(a, b, None, 4.8, 500)["relation"] == "unsnapped"


def test_all_pairs_and_existing_rule():
    a, b, c = stop(0), stop(1), stop(2)
    b.node_idx = c.node_idx = 0
    pairs = [compare(x, y, None, 4.8, 500) for x, y in [(a, b), (a, c), (b, c)]]
    assert pairs[0]["ab_m"] == 5
    assert classify([a, b, c], pairs, "review", False) == ("same_node_candidate", "")
    assert classify([a, b, c], pairs, "review", True)[0] == "priority"
    assert classify([a, b, c], pairs, "stale", False)[0] == "priority"
    pairs[-1]["relation"] = "walkable_both"
    assert classify([a, b, c], pairs, "review", False)[0] == "inspect"
    pairs[-1]["offset_m"] = 26
    assert classify([a, b, c], pairs, "review", False) == ("priority", "offset_gt_25m")
