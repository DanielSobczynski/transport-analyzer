import json
from pathlib import Path

import numpy as np
import pytest

from transport_analyzer.routing.footpaths import load_paths
from transport_analyzer.routing.trips import trip_scan
from transport_analyzer.settings import load_settings


@pytest.mark.parametrize(
    "walk,minimum,expected",
    [(95, 120, True), (120, 120, True), (121, 120, False), (60, 121, False), (90, 90, True)],
)
def test_ready_time(walk, minimum, expected):
    rows = [(0, 10, 1, 2, 0, 0, 0), (130, 140, 3, 4, 1, 0, 0)]
    labels, _ = trip_scan(rows, {1: 0}, minimum, footpaths={2: [(3, walk)]})
    assert (4 in labels) == expected
    assert 3 not in labels


def test_no_chaining_or_initial_walk():
    rows = [(0, 10, 1, 2, 0, 0, 0), (400, 500, 4, 5, 1, 0, 0)]
    for paths in [{2: [(3, 10)], 3: [(4, 10)]}, {1: [(4, 10)]}, {4: [(2, 10)]}]:
        assert trip_scan(rows, {1: 0}, footpaths=paths)[0] == {1: 0, 2: 10}


def test_walk_must_not_suppress_alighting():
    rows = [(0, 10, 1, 2, 0, 0, 0), (1, 30, 1, 3, 1, 0, 0), (160, 170, 4, 5, 2, 0, 0)]
    labels, _ = trip_scan(rows, {1: 0}, footpaths={2: [(3, 5)], 3: [(4, 5)]})
    assert labels[3] == 30 and labels[5] == 170


def test_no_walking_from_forbidden_exit():
    rows = [(0, 10, 1, 2, 0, 0, 1), (200, 210, 3, 4, 1, 0, 0)]
    assert trip_scan(rows, {1: 0}, footpaths={2: [(3, 1)]})[0] == {1: 0}


def test_zero_cost_tie_and_deadline():
    rows = [(0, 1, 3, 4, 1, 0, 0), (0, 0, 1, 2, 0, 0, 0)]
    paths = {2: [(3, 0)]}
    assert trip_scan(rows, {1: 0}, 0, 1, footpaths=paths)[0][4] == 1
    assert 4 not in trip_scan(rows, {1: 0}, 0, 0, footpaths=paths)[0]


def test_read_walk_cost_and_validate(tmp_path):
    routing = load_settings(Path.cwd())[1]
    meta = {
        "snapshot": "s",
        "gtfs_build": "b",
        "directed_transfers": 1,
        "min_transfer_s": 120,
        "limit_m": routing.max_transfer_walk_m,
        "walking_speed_kmh": routing.walking_speed_kmh,
    }
    (tmp_path / "summary.json").write_text(json.dumps(meta))
    np.savez(
        tmp_path / "transfers.npz",
        indptr=[0, 0, 1, 1],
        to_stop=[2],
        walk_s=[40],
        transfer_s=[120],
    )
    assert load_paths(tmp_path, "s", "b", 2, routing) == {1: [(2, 40)]}
    with pytest.raises(ValueError):
        load_paths(tmp_path, "s", "wrong", 2, routing)
    with pytest.raises(ValueError):
        load_paths(tmp_path, "s", "b", 3, routing)
