import json

import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import box

from transport_analyzer.accessibility.equity import BUDGETS, build, evaluate, gini


@pytest.fixture
def study():
    p = gpd.GeoDataFrame(
        {
            "point_idx": range(5),
            "area": ["city"] + ["outside_city"] * 4,
            "population": [10, 20, 30, 40, 50],
        },
        geometry=gpd.points_from_xy([50, 100, 2000, 3000, 3500], [2500] * 5),
        crs=2180,
    )
    rows = []
    for m in BUDGETS:
        p[f"hits_{m}"] = [2, 0, 1, 0, 0]
        p[f"sample_{m}"] = ["all", "none", "some", "no_link", "alternative_only"]
        p[f"status_{m}"] = ["covered"] * 3 + ["no_link", "alternative_only"]
        for area, total, walk, hits in [
            ("city", 10, 10, [10, 10]),
            ("outside_city", 140, 50, [0, 30]),
            ("study_area", 150, 60, [10, 40]),
        ]:
            for start, x in zip(["06:00:00", "07:00:00"], hits, strict=True):
                rows.append(
                    {
                        "area": area,
                        "minutes": m,
                        "day": "weekday",
                        "date": "2026-12-22",
                        "start": start,
                        "residents": total,
                        "walk_covered": walk,
                        "boardable": x,
                    }
                )
    return (
        p,
        pd.DataFrame(rows),
        {
            "scenarios": 2,
            "days": {"weekday": "2026-12-22"},
            "starts": ["06:00:00", "07:00:00"],
            "walking_speed_kmh": 4.8,
        },
    )


def test_gini():
    assert gini({1: 2, 2: 2, 0: 1}) == pytest.approx(1 / 3)
    assert gini({1: 4}) == 0
    assert gini({0: 4}) is None
    assert gini({}) is None


def test_indicators(study):
    metrics, hist = evaluate(*study)
    row = metrics.iloc[0]
    assert row.mean_pct == pytest.approx(100 / 6)
    assert row.among_walk_pct == pytest.approx(100 * 5 / 12)
    assert row.mean_pct + row.walk_gap_pp + row.schedule_gap_pp == pytest.approx(100)
    assert hist.residents.iloc[:3].tolist() == [20, 30, 10]


@pytest.mark.parametrize("error", ["duplicate", "missing", "mismatch", "flag", "decreasing"])
def test_input_checks(study, error):
    p, t, meta = study
    if error == "duplicate":
        p.loc[1, "point_idx"] = 0
    if error == "missing":
        t = t.iloc[1:]
    if error == "mismatch":
        t.loc[0, "boardable"] = 0
    if error == "flag":
        p.loc[1, "sample_5"] = "some"
    if error == "decreasing":
        p.loc[2, "hits_10"] = 0
    with pytest.raises(ValueError):
        evaluate(p, t, meta)


def test_build(study, tmp_path):
    p, t, meta = study
    p.to_file(tmp_path / "persistence.gpkg", layer="demand", index=False)
    t.to_csv(tmp_path / "comparison.csv", index=False)
    (tmp_path / "summary.json").write_text(json.dumps(meta))
    boundary = tmp_path / "extent.gpkg"
    gpd.GeoDataFrame(geometry=[box(0, 0, 5000, 5000)], crs=2180).to_file(boundary)
    out = build(tmp_path, tmp_path / "out", boundary)
    edge = pd.read_csv(out / "edge.csv")
    assert edge.residents.tolist() == [20, 120] * 3
    assert len(pd.read_csv(out / "equity.csv")) == 9
