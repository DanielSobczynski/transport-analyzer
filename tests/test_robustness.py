import json

import geopandas as gpd
import pandas as pd
import pytest
from shapely.geometry import box

from transport_analyzer.accessibility import clusters, robustness
from transport_analyzer.accessibility.screening import BUDGETS, summarize

META = {"scenarios": 20, "walking_speed_kmh": 4.8}
BOUND = box(-100, -2000, 4000, 4000)


def sample():
    p = gpd.GeoDataFrame(
        {
            "point_idx": range(7),
            "grid_id": range(7),
            "population": [10, 20, 30, 40, 50, 60, 70],
            "area": ["outside_city"] * 7,
        },
        geometry=[
            box(x * 125, y * 125, x * 125 + 125, y * 125 + 125)
            for x, y in [(0, 0), (1, 1), (2, 1), (3, 1), (4, 1), (5, 1), (12, 1)]
        ],
        crs=2180,
    )
    for m in BUDGETS:
        p[f"class_{m}"] = [
            "very_low",
            "low",
            "moderate",
            "high",
            "alternative_only",
            "unsnapped",
            "no_link",
        ]
        p[f"hits_{m}"] = [4, 5, 10, 15, 0, 0, 0]
    return p


def test_cutoffs_and_merges():
    t, d = robustness.audit(sample().iloc[::-1], META, BOUND)
    assert t.residents.tolist() == [10, 10, 30, 30, 60, 60, 70, 70] * 3
    assert t.clusters.tolist() == [1, 1, 2, 1, 2, 1, 1, 1] * 3
    r = d.set_index("cluster_id").loc["15_schedule_0"]
    assert r.queen_residents == 30 and r.queen_rank == 1 and r.strict_pct == 100
    assert r.rook_share_pct == pytest.approx(100 / 3)
    assert r.edge_pct == 100
    assert d[d.cluster_id == "15_no_link_6"].edge_pct.item() == 0


def test_boundary():
    with pytest.raises(ValueError, match="boundary"):
        robustness.audit(sample(), META, box(0, 0, 125, 125))


def test_empty():
    t, d = robustness.audit(sample().iloc[[4, 5]], META, BOUND)
    assert d is None and t.clusters.sum() == 0


def test_reports(tmp_path):
    p = sample()
    src = tmp_path / "screening" / "pilot"
    src.mkdir(parents=True)
    (src / "summary.json").write_text(json.dumps(META), encoding="utf-8")
    p.to_file(src / "screening.gpkg", layer="cells", index=False)
    summarize(p).to_csv(src / "classes.csv", index=False)
    boundary = tmp_path / "boundary.gpkg"
    gpd.GeoDataFrame(geometry=[BOUND], crs=2180).to_file(boundary, index=False)
    source = clusters.build(src, tmp_path / "clusters")
    out = robustness.build(source, boundary, tmp_path / "out")
    assert len(gpd.read_file(out / "audit.gpkg")) == 9
    assert len(pd.read_csv(out / "sensitivity.csv")) == 24
    ref = pd.read_csv(source / "totals.csv")
    ref.loc[0, "residents"] += 1
    ref.to_csv(source / "totals.csv", index=False)
    with pytest.raises(ValueError, match="totals"):
        robustness.build(source, boundary, tmp_path / "out")
