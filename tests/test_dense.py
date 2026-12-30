import pandas as pd
import pytest

from transport_analyzer.routing.lesson import clock
from transport_analyzer.temporal.dense import STARTS, check_pilot, profiles


def sample():
    return pd.DataFrame(
        [
            {
                "origin_idx": 1,
                "name": "X",
                "day": "A",
                "date": "2026-12-25",
                "start": clock(s),
                "start_s": s,
                "minutes": 60,
                "cells": i,
                "residents": 192 - i,
                "city_residents": 0,
                "poi": i,
                "city_poi": 0,
            }
            for i, s in enumerate(STARTS)
        ]
    )


def test_distribution_and_sensitivity():
    stats, changes = profiles(sample().iloc[::-1])
    r = stats.iloc[0]
    assert r.samples == 193 and r["median"] == 96
    assert r.p10 == pytest.approx(19.2) and r.p90 == pytest.approx(172.8)
    assert r.stability_pct == pytest.approx(100 / 9)
    assert r.best_start == "06:00:00" and r.worst_start == "22:00:00"
    assert len(changes) == 192 and changes.delta_residents.eq(-1).all()
    assert changes.iloc[-1].to_start == "22:00:00"
    assert pd.isna(stats.iloc[1].cv_pct) and pd.isna(stats.iloc[1].stability_pct)


def test_no_cross_day_step():
    a = sample()
    b = a.assign(day="B", date="2026-12-26")
    stats, steps = profiles(pd.concat([a, b], ignore_index=True))
    assert len(stats) == 8 and len(steps) == 384


def test_reject_gap():
    with pytest.raises(ValueError, match="Incomplete"):
        profiles(sample().iloc[1:])


def test_pilot():
    a = sample()
    pilot = a.iloc[[0, 18]].copy()
    assert check_pilot(a, pilot, [21600, 27000]) == 2
    pilot.loc[18, "residents"] = 0
    with pytest.raises(ValueError, match="residents"):
        check_pilot(a, pilot, [21600, 27000])
    with pytest.raises(ValueError, match="mismatch"):
        check_pilot(a, pilot.iloc[:1], [21600, 27000])
