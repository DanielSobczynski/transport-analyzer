import json

import geopandas as gpd
import pandas as pd
import pytest

from transport_analyzer.accessibility.coverage import build, classify, summarize


@pytest.fixture
def sample():
    p = gpd.GeoDataFrame(
        {
            "point_idx": range(6),
            "population": [5, 10, 20, 30, 40, 50],
            "in_city": [True] * 3 + [False] * 3,
            "node_idx": [0, 1, 2, 3, 4, None],
            "snap_status": ["main"] * 3 + ["local", "main", "too_far"],
            "access_best_s": [300, 600, 900, None, None, None],
            "access_alt_s": [None, None, None, 600, None, None],
        },
        geometry=gpd.points_from_xy(range(6), range(6)),
        crs=2180,
    )
    ref = {
        "points": 6,
        "residents": 155,
        "reached_residents": 35,
        "unsnapped_residents": 50,
        "alternative_only_residents": 30,
    }
    return p, {
        "snapshot": "fixture",
        "attribution": "OSM",
        "walking_speed_kmh": 4.8,
        "access": {
            "limit_m": 1200,
            "demand": ref,
            "city_demand": dict(
                ref, points=3, residents=35, unsnapped_residents=0, alternative_only_residents=0
            ),
        },
    }


def test_weighted_thresholds(sample):
    t = summarize(classify(*sample))
    assert t.covered.tolist() == [5, 15, 35, 5, 15, 35, 0, 0, 0]
    assert t.alternative_only.tolist()[:3] == [0, 30, 30]
    assert t.no_link.tolist()[:3] == [100, 60, 40]
    assert t.unsnapped.tolist()[:3] == [50] * 3
    assert t.coverage_pct.iloc[2] == round(3500 / 155, 4)


def test_alt_at_shorter_budget(sample):
    p, meta = sample
    p.loc[2, ["snap_status", "access_alt_s"]] = ["local", 301]
    row = classify(p, meta).iloc[2]
    assert (row.status_5, row.status_10, row.status_15) == (
        "no_link",
        "alternative_only",
        "covered",
    )


@pytest.mark.parametrize(
    "error", ["radius", "duplicate", "population", "summary", "attachment"]
)
def test_reject_bad_inputs(sample, error):
    p, meta = sample
    if error == "radius":
        meta["access"]["limit_m"] = 1199
    if error == "duplicate":
        p.loc[1, "point_idx"] = 0
    if error == "population":
        p.loc[0, "population"] = -1
    if error == "summary":
        meta["access"]["city_demand"]["residents"] = 42
    if error == "attachment":
        p.loc[0, "node_idx"] = None
    with pytest.raises(ValueError):
        classify(p, meta)


def test_export(sample, tmp_path):
    p, meta = sample
    p.to_parquet(tmp_path / "demand.parquet")
    (tmp_path / "summary.json").write_text(json.dumps(meta))
    out = build(tmp_path, tmp_path / "reports")
    q = gpd.read_file(out / "coverage.gpkg", layer="demand")
    assert q.crs.to_epsg() == 2180 and len(q) == 6
    assert q.status_15.tolist()[-3:] == ["alternative_only", "no_link", "unsnapped"]
    assert len(pd.read_csv(out / "coverage.csv")) == 9
    assert json.loads((out / "summary.json").read_text())["snapshot"] == "fixture"
