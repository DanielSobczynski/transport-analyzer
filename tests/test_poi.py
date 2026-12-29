import json
from pathlib import Path

import geopandas as gpd
import pandas as pd
import pytest

from transport_analyzer.accessibility.poi import build, mapping, prepare, rank

CONFIG = Path("config/poi_groups.toml")
META = {"start": "07:30:00", "deadline": "09:30:00", "poi": 5}


def sample():
    return gpd.GeoDataFrame(
        {
            "category": ["Pharmacy", "pharmacy", "bus-stop", "Other", "pharmacy"],
            "poi_id": ["A", "B", "C", "D", "E"],
            "point_idx": [7, 6, 8, 9, 10],
            "in_city": [True, True, True, False, False],
            "best_s": [900, 900, 0, 901, None],
            "walk_s": [930, 900, 0, 901, None],
            "transit_s": [900, None, None, None, None],
            "best_mode": ["transit", "walk", "walk", "walk", "unreached"],
        },
        geometry=gpd.points_from_xy(range(5), range(5)),
        crs=2180,
    )


def test_ties_and_supply():
    p = sample().iloc[[0, 1, 4]]
    first, second = rank(p, "best_s", 2)
    assert first["point_idx"] == 6 and second["point_idx"] == 7
    assert rank(p, "best_s", 3)[1]["status"] == "not_reached"
    assert rank(p, "best_s", 5)[1]["status"] == "insufficient_supply"
    assert len(rank(p, "best_s", 1)) == 1


def test_duplicate_group():
    with pytest.raises(ValueError, match="duplicate"):
        mapping({"health": ["Pharmacy"], "other": [" pharmacy "]})


@pytest.mark.parametrize(
    "column,value", [("poi_id", "B"), ("category", " "), ("category", None), ("point_idx", 6)]
)
def test_bad_data(column, value):
    p = sample()
    p.loc[0, column] = value
    with pytest.raises(ValueError):
        prepare(p, META, {})


def test_gpkg_export(tmp_path):
    p = sample()
    p.to_file(tmp_path / "accessibility.gpkg", layer="poi", index=False)
    (tmp_path / "summary.json").write_text(json.dumps(META), encoding="utf-8")
    rows = []
    for m in (15, 30, 45, 60):
        for mode, city, total in [
            ("walk_only", 2, 2),
            ("combined", 3, 3),
            ("via_transit", 1, 1),
        ]:
            if m > 15 and mode != "via_transit":
                city, total = 3, 4
            rows.append({"mode": mode, "minutes": m, "poi": total, "city_poi": city})
    csv = tmp_path / "coverage.csv"
    pd.DataFrame(rows).to_csv(csv, index=False)
    out = tmp_path / "results"
    table, unknown = build(tmp_path, CONFIG, 2, out)
    assert unknown == ["other"]
    assert table.service_categories.tolist() == [1] * 4
    assert table.all_poi.tolist() == [3, 4, 4, 4]
    assert table.transport.tolist() == [1] * 4
    assert table.service_poi.tolist() == [2] * 4
    assert table.unmapped.tolist() == [0, 1, 1, 1]
    near = pd.read_csv(out / "nearest.csv")
    assert len(near.query("area=='extent' and mode=='combined' and category=='pharmacy'")) == 2
    rows[0]["poi"] = 9
    pd.DataFrame(rows).to_csv(csv, index=False)
    with pytest.raises(ValueError, match="Coverage"):
        build(tmp_path, CONFIG, 2, tmp_path / "bad")
