import pandas as pd
import pytest

from transport_analyzer.gtfs.time import service_seconds as t
from transport_analyzer.network.check_access import compare
from transport_analyzer.routing.lesson import clock, enumerate_journeys


def test_exact_boarding_and_change():
    assert enumerate_journeys(t("07:30:00")) == [
        (t("07:59:00"), ("feeder", "express")),
        (t("08:06:00"), ("direct",)),
    ]


def test_one_second_late():
    assert enumerate_journeys(t("07:30:01")) == [(t("08:06:00"), ("direct",))]
    assert enumerate_journeys(t("07:31:01")) == []


def test_transfer_threshold():
    assert enumerate_journeys(t("07:30:00"), 60)[0] == (t("07:56:00"), ("feeder", "early"))
    assert enumerate_journeys(t("07:30:00"), 121)[0][1] == ("direct",)
    assert clock(t("24:05:00")) == "24:05:00"


def test_equal_counts_can_hide_differences(tmp_path):
    for name, key, seconds in [("access", 2, 3), ("egress", 3, 4)]:
        pd.DataFrame(
            {
                "point_idx": [1, key],
                "physical_key": [1, 1],
                "walk_s": [seconds, 2],
                "total_m": [float(seconds), 2.0],
            }
        ).to_parquet(tmp_path / f"{name}.parquet")
    stats = compare(tmp_path)
    assert stats["access_only"] == stats["egress_only"] == 1
    assert stats["different_seconds"] == stats["different_over_1mm"] == 1
    pd.DataFrame({"point_idx": [1, 1], "physical_key": [1, 1]}).to_parquet(
        tmp_path / "access.parquet"
    )
    with pytest.raises(ValueError, match="Duplicate"):
        compare(tmp_path)
