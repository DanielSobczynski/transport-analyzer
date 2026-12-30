import json

import geopandas as gpd
import pytest
from shapely.geometry import LineString

from transport_analyzer.accessibility.site import add_context, build, pack_profiles


@pytest.fixture
def profile():
    values = {"residents": 100, "city_residents": 80, "poi": 10, "city_poi": 5}
    keys = {"origin_idx": 123, "date": "2026-12-25"}
    metric = dict(minutes=60, mode="combined", **values)
    scenario = dict(start="07:30:00", metrics=[metric], **keys)
    rows = [
        dict(start=f"{6 + i // 12:02}:{5 * (i % 12):02}:00", **keys, **metric)
        for i in range(193)
    ]
    return {"thresholds_min": [60], "scenarios": [scenario]}, rows


def test_order(profile):
    catalog, rows = profile
    rows[-1]["residents"] = 200
    data = pack_profiles(catalog, reversed(rows))
    assert data["series"]["123|2026-12-25|60"][-1] == [200, 80, 10, 5]


@pytest.mark.parametrize(
    "error",
    ["Duplicate sample", "Incomplete profile", "Map and profile disagree", "Invalid sample"],
)
def test_profile_checks(profile, error):
    catalog, rows = profile
    if error == "Duplicate sample":
        rows.append(rows[0])
    elif error == "Incomplete profile":
        rows.pop()
    elif error == "Map and profile disagree":
        rows[18]["city_poi"] = 4
    else:
        rows[0]["start"] = "06:01:00"
    with pytest.raises(ValueError, match=error):
        pack_profiles(catalog, rows)


def test_wrong_run(tmp_path):
    (tmp_path / "summary.json").write_text('{"pilot":"unrelated"}', encoding="utf-8")
    with pytest.raises(ValueError, match="Sprint 5"):
        build(tmp_path, tmp_path, tmp_path / "out")


def test_streets(tmp_path):
    line = LineString([(564000, 241000), (564050, 241050)])
    gpd.GeoDataFrame(
        {"way_id": [1, 1, 2], "segment": [1, 1, 1], "highway": ["primary", "primary", "track"]},
        geometry=[line, line.reverse(), line],
        crs=2180,
    ).to_parquet(tmp_path / "edges.parquet")
    catalog = {"layers": {}}
    add_context(tmp_path / "edges.parquet", tmp_path, catalog)
    path = tmp_path / catalog["layers"]["streets"]["file"]
    assert len(json.loads(path.read_bytes())["features"]) == 1
