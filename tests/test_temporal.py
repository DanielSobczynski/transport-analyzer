import tomllib
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from transport_analyzer.temporal.batch import compare, day_matches, metrics
from transport_analyzer.temporal.schedule import plan


def test_default_plan():
    config = tomllib.loads(Path("config/temporal.toml").read_text(encoding="utf-8"))
    days, starts, codes, base = plan(config)
    assert len(days) * len(starts) * len(codes) == 60
    assert base == "weekday" and 27000 in starts
    for invalid in (["07:30:00", "7:30:00"], ["12:00:00", "23:01:00"]):
        config["experiment"]["starts"] = invalid
        with pytest.raises(ValueError):
            plan(config)


def test_comparison():
    rows = [
        {
            "day": day,
            "origin_idx": 1,
            "name": "X",
            "start": t,
            "minutes": 60,
            "residents": n,
            "poi": 0,
        }
        for day, t, n in [("A", 1, 100), ("B", 2, 30), ("A", 2, 60), ("B", 1, 25)]
    ]
    table, variation = compare(rows, "A")
    assert table.change_residents_pct.tolist() == [0, -50, 0, -75]
    assert table.change_poi_pct.isna().all()
    assert variation.mean_residents.tolist() == [80, 27.5]


def test_identical_days():
    rows = [
        {"day": d, "origin_idx": 0, "start": s, "times": {"sha256": v}}
        for d, s, v in [
            ("A", 1, "x"),
            ("B", 1, "x"),
            ("C", 1, "x"),
            ("A", 2, "y"),
            ("B", 2, "y"),
        ]
    ]
    assert day_matches(rows) == [["A", "B"]]


def test_metrics():
    frames = {
        "demand": pd.DataFrame(
            {"point_idx": [1, 0], "population": [40, 20], "in_city": [False, True]}
        ),
        "poi": pd.DataFrame({"point_idx": [2], "in_city": [True]}),
    }
    table = pd.DataFrame(
        metrics(frames, np.array([0, 901, np.inf]), np.array([np.inf, 900, 3600]))
    )
    assert len(table) == 12
    combined = table.loc[table["mode"] == "combined"]
    assert combined.residents.tolist() == [60] * 4
    assert combined.city_residents.tolist() == [20] * 4
    assert combined.poi.tolist() == [0, 0, 0, 1]
