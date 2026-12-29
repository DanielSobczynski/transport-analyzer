from itertools import permutations

import pytest

from transport_analyzer.gtfs.time import service_seconds
from transport_analyzer.routing.csa import scan
from transport_analyzer.routing.lesson import ACCESS, EGRESS, RIDES, enumerate_journeys


@pytest.mark.parametrize("start", ["07:30:00", "07:30:01", "07:31:00", "07:31:01"])
@pytest.mark.parametrize("minimum", [0, 60, 120, 121])
def test_reference(start, minimum):
    t = service_seconds(start)
    labels = scan(
        [(r.dep, r.arr, r.origin, r.target) for r in RIDES],
        {s: t + d for s, d in ACCESS.items()},
        minimum,
    )
    expected = enumerate_journeys(t, minimum)
    if expected:
        assert labels["D"] + EGRESS == expected[0][0]
    else:
        assert "D" not in labels


def test_equal_departures_and_cycle():
    for batch in permutations([(1, 1, 1, 2), (1, 1, 2, 1), (1, 1, 2, 3), (1, 2, 3, 4)]):
        assert scan(batch, {1: 1}) == {1: 1, 2: 1, 3: 1, 4: 2}
        assert scan(batch, {1: 1}, 1) == {1: 1, 2: 1}


def test_initial_boarding_option_survives_earlier_arrival():
    assert scan([(0, 3, 1, 2), (5, 7, 2, 3)], {1: 0, 2: 5}, 10) == {1: 0, 2: 3, 3: 7}


def test_deadline_and_midnight():
    assert scan([(86399, 86400, 1, 2), (86400, 86401, 2, 3)], {1: 86399}, deadline=86400) == {
        1: 86399,
        2: 86400,
    }
    assert scan([], {}) == {}


def test_reject_invalid():
    with pytest.raises(ValueError):
        scan([(3, 4, 1, 2), (2, 5, 1, 2)], {1: 0})
    with pytest.raises(ValueError):
        scan([(3, 2, 1, 2)], {1: 0})
    with pytest.raises(ValueError):
        scan([], {1: 0}, -1)
