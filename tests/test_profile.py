import geopandas as gpd
import numpy as np
import pandas as pd
import pytest

from transport_analyzer.routing.multimodal import transit_times
from transport_analyzer.routing.profile import (
    categories,
    select_point,
    target_info,
    validate_times,
)


def test_exact_boarding_boundary():
    rows = [(27600, 28020, 1, 2, 0, 0, 0), (28260, 28440, 3, 4, 1, 0, 0)]
    a = (np.array([0, 1, 1]), np.array([1]), np.array([92]))
    e = (np.array([0, 0, 0, 0, 0, 1]), np.array([1]), np.array([6]))

    def arrival(start):
        return transit_times(
            0, a, e, rows, {2: [(3, 206)]}, start, start + 3600, 120, "driver"
        )[0][1]

    assert arrival(27000) == 1446
    assert arrival(27508) == 938
    assert np.isinf(arrival(27509))


def test_equal_horizons():
    m = {"start_s": 27000, "end_s": 34200}
    validate_times(m, [27000, 30600], 60, 120)
    for starts in ([26999], [30601], [27000, 27000], []):
        with pytest.raises(ValueError):
            validate_times(m, starts, 60, 120)


def test_categories_and_nulls():
    frame = pd.DataFrame(
        {
            "category": ["bus_stop", "hospital", "hospital"],
            "point_idx": [1, 2, 3],
            "walk_s": [1, 901, None],
            "transit_s": [None, 900, None],
            "best_s": [1, 900, None],
            "best_mode": ["walk", "transit", "unreached"],
        }
    )
    table = categories(frame, 15).set_index("category")
    assert table.loc["hospital", "additional"] == 1
    assert table.loc["bus_stop", "additional"] == 0
    assert target_info(frame, 2, 27000)["arrival"] == "07:45:00"
    assert target_info(frame, 3, 27000)["arrival"] is None


def test_nearest_populated():
    frame = gpd.GeoDataFrame(
        {"population": [0, 1, 1], "point_idx": [7, 4, 3]},
        geometry=gpd.points_from_xy([0, -1, 1], [0, 0, 0]),
        crs=2180,
    )
    assert select_point(frame, [0, 0]) == (3, 1)
    with pytest.raises(ValueError):
        select_point(frame, [200, 0])
