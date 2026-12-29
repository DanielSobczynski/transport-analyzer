from itertools import permutations

import pytest

from transport_analyzer.routing.lesson import ACCESS, EGRESS, RIDES, enumerate_journeys
from transport_analyzer.routing.trips import trip_scan


@pytest.mark.parametrize("minimum", [0, 60, 120, 121])
def test_reference(minimum):
    rows = [(r.dep, r.arr, r.origin, r.target, i, 0, 0) for i, r in enumerate(RIDES)]
    labels, _ = trip_scan(rows, {k: 27000 + v for k, v in ACCESS.items()}, minimum)
    assert labels["D"] + EGRESS == enumerate_journeys(27000, minimum)[0][0]


def test_stay_aboard_without_boarding_or_exit():
    rows = [(1, 2, 1, 2, 0, 0, 1), (2, 3, 2, 3, 0, 1, 0), (2, 4, 2, 4, 1, 0, 0)]
    assert trip_scan(rows, {1: 1}) == ({1: 1, 3: 3}, {0})


@pytest.mark.parametrize(
    "code,driver,regular",
    [(0, True, True), (1, False, False), (2, False, False), (3, True, False)],
)
def test_rules(code, driver, regular):
    for policy, expected in [("driver", driver), ("regular", regular)]:
        for p, q in [(code, 0), (0, code)]:
            labels, _ = trip_scan([(0, 2, 1, 2, 0, p, q)], {1: 0}, policy=policy)
            assert (2 in labels) == expected


def test_change_boundary_and_deadline():
    rows = [
        (0, 5, 1, 2, 0, 0, 0),
        (124, 125, 2, 3, 1, 0, 0),
        (125, 127, 2, 4, 2, 0, 0),
        (127, 130, 4, 5, 2, 0, 0),
    ]
    labels, _ = trip_scan(rows, {1: 0}, deadline=127)
    assert labels == {1: 0, 2: 5, 4: 127}


def test_reachable_trip_even_without_arrival_improvement():
    rows = [(0, 1, 1, 2, 0, 0, 0), (1, 2, 2, 3, 0, 1, 0)]
    assert trip_scan(rows, {1: 0, 2: 0})[0][3] == 2


def test_same_time_forward_only():
    rows = [(1, 1, 1, 2, 0, 0, 0), (1, 1, 2, 3, 0, 0, 0), (1, 2, 3, 4, 0, 1, 0)]
    assert trip_scan(rows, {2: 1})[0] == {2: 1, 3: 1, 4: 2}
    assert trip_scan(rows, {1: 1})[0][4] == 2


def test_tied_changes():
    for rows in permutations(
        [(1, 1, 1, 2, 0, 0, 0), (1, 1, 2, 1, 1, 0, 0), (1, 3, 2, 3, 2, 0, 0)]
    ):
        assert trip_scan(rows, {1: 1}, 0)[0][3] == 3


def test_invalid_sequence():
    with pytest.raises(ValueError, match="sequence"):
        trip_scan([(1, 2, 1, 2, 0, 0, 0), (2, 3, 4, 5, 0, 0, 0)], {1: 1})
