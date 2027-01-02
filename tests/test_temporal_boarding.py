import pandas as pd
import pytest

from transport_analyzer.accessibility.boarding import analyse
from transport_analyzer.temporal.boarding import BUDGETS, check, compare, spatial


def test_repeated_point():
    with pytest.raises(ValueError, match="identifiers"):
        analyse(pd.DataFrame({"point_idx": [1, 1]}), None, [], 0, 3600)


def test_paired_comparison():
    table = pd.DataFrame(
        {
            "area": "city",
            "day": ["holiday", "weekday"],
            "minutes": 15,
            "start": "07:30:00",
            "date": ["25", "22"],
            "residents": 80,
            "walk_covered": 60,
            "boardable": [30, 50],
        }
    )
    row = compare(table, "weekday").iloc[0]
    assert row.delta_pp == -25 and row.among_walk_pct == 50
    info = {"date": "25", "start": "07:30:00"}
    ref = table.iloc[:1].drop(columns=["date", "day", "start"])
    check(table, ref, info)
    with pytest.raises(AssertionError):
        check(table, ref.assign(boardable=31), info)


def test_sample_flags():
    p = pd.DataFrame({"point_idx": [1, 2, 3, 4, 5, 6]})
    for m in BUDGETS:
        p[f"status_{m}"] = ["covered"] * 3 + ["alternative_only", "no_link", "unsnapped"]
    hits = {m: pd.Series([0, 2, 1, 0, 0, 0], index=[6, 1, 2, 3, 4, 5]) for m in BUDGETS}
    q = spatial(p, hits, 2)
    assert q.sample_15.tolist() == [
        "all",
        "some",
        "none",
        "alternative_only",
        "no_link",
        "unsnapped",
    ]
