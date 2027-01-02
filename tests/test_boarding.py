import pandas as pd
import pytest

from transport_analyzer.accessibility.boarding import analyse, summarize


def run(rows, policy="driver", end=1901, walk=90):
    p = pd.DataFrame(
        {
            "point_idx": [7, 9, 10],
            "area": ["city", "city", "outside_city"],
            "population": [30, 70, 10],
            "access_best_s": [90, 150, None],
        }
    )
    for m in (5, 10, 15):
        p[f"status_{m}"] = ["covered", "covered", "unsnapped"]
    links = pd.DataFrame(
        [(7, 1, walk), (7, 2, 120), (9, 2, 150), (11, 2, 0)],
        columns=["point_idx", "physical_key", "walk_s"],
    )
    return analyse(p, links, rows, 1000, end, policy)


def test_later_walk_catches_first_departure():
    p = run(
        [
            (1089, 1100, 1, 2, 0, 0, 0),
            (1120, 1190, 2, 3, 1, 0, 0),
            (1250, 1300, 1, 2, 1, 0, 0),
            (1300, 1600, 2, 3, 2, 0, 0),
        ]
    )
    assert p.trips_5.tolist() == [2, 1, 0]
    assert p.wait_s.iloc[:2].tolist() == [0, 150]
    assert p.physical_key.iloc[0] == 2
    assert p.boarding_5.iloc[2] == "unsnapped"
    t = summarize(p).iloc[0]
    assert t.boardable == 100 and t.two_plus_trips == 30 and t.mean_wait_min == 1.75


def test_policies_deadlines_and_ties():
    rows = [
        (1100, 1200, 1, 2, 0, 1, 0),
        (1200, 1400, 2, 3, 1, 3, 0),
        (1200, 1300, 1, 2, 2, 3, 0),
        (1900, 2000, 1, 3, 3, 0, 0),
        (1901, 2100, 2, 3, 4, 0, 0),
    ]
    assert run(rows).walk_s.iloc[0] == 90
    p = run(rows, "regular", end=2200)
    assert p.trips_10.sum() == 0 and p.trips_15.sum() == 1
    assert p.board_s.iloc[0] == 900


def test_no_service():
    p = run([])
    t = summarize(p)
    assert t.mean_wait_min.isna().all()
    assert t.no_departure.iloc[0] == 100 and t.boardable.sum() == 0


def test_truncated_window():
    with pytest.raises(ValueError, match="Exclusive"):
        run([], end=1900)


def test_inconsistent_links():
    with pytest.raises(ValueError, match="baseline"):
        run([], walk=80)
