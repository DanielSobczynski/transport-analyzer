from transport_analyzer.routing.journey import legs
from transport_analyzer.routing.trips import trip_scan


def test_transfer_and_continuation():
    rows = [(10, 30, 1, 2, 0, 0, 1), (31, 50, 2, 3, 0, 1, 0), (175, 200, 4, 5, 1, 0, 0)]
    trace = {}
    trip_scan(rows, {1: 5}, footpaths={3: [(4, 70)]}, trace=trace)
    result = legs(trace[5], "home", "work", 0, 205)
    assert [(s["kind"], s["seconds"]) for s in result] == [
        ("access", 5),
        ("wait", 5),
        ("ride", 40),
        ("transfer_walk", 70),
        ("wait", 55),
        ("ride", 25),
        ("egress", 5),
    ]
    assert 2 not in trace


def test_new_arrival_does_not_change_boarded_prefix():
    rows = [
        (10, 20, 1, 2, 0, 0, 0),
        (20, 30, 2, 3, 0, 0, 0),
        (21, 25, 1, 3, 1, 0, 0),
        (30, 40, 3, 4, 0, 0, 0),
    ]
    trace = {}
    trip_scan(rows, {1: 0}, trace=trace)
    result = legs(trace[4], "home", "work", 0, 41)
    assert result[2]["instance"] == 0 and result[2]["seconds"] == 30
    assert trace[3][-1] == 25


def test_same_stop_change():
    trace = {}
    trip_scan([(10, 15, 1, 2, 0, 0, 0), (135, 150, 2, 3, 1, 0, 0)], {1: 10}, trace=trace)
    result = legs(trace[3], "x", "y", 0, 151)
    assert [s["kind"] for s in result] == ["access", "ride", "wait", "ride", "egress"]
    assert result[2]["seconds"] == 120


def test_walk_and_midnight():
    result = legs(None, "x", "y", 86300, 86500)
    assert result[0]["end"] == "24:01:40"
    assert result[0]["seconds"] == 200
