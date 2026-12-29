import json
from xml.etree import ElementTree

import pandas as pd
import pytest

from transport_analyzer.accessibility.population import build, cumulative


def test_exact_weighted_targets_and_missing():
    frame = pd.DataFrame({"population": [1, 12, 12, 25, 51], "time": [0, 901, 901, 1200, None]})
    total, c, t = cumulative(frame, "time", 3600)
    assert total == 101 and c[900] == 1 and c[901] == 25
    assert t[10] == 901 and t[25] == 1200 and t[50] is None


def test_zero_base():
    with pytest.raises(ValueError, match="denominator"):
        cumulative(pd.DataFrame({"population": [0], "time": [0]}), "time", 3600)


def make_grid(folder, origin=0, start="07:30:00"):
    folder.mkdir()
    meta = {
        "origin_idx": origin,
        "snapshot": "s",
        "access_build": "a",
        "date": "2026-12-25",
        "start": start,
        "deadline": "09:30:00",
        "attribution": "A & B",
        "cells": 3,
        "residents": 100,
    }
    (folder / "summary.json").write_text(json.dumps(meta), encoding="utf-8")
    cells = pd.DataFrame(
        {
            "grid_id": [1, 2, 3],
            "population": [10, 40, 50],
            "in_city": [True, True, False],
            "source_year": 2021,
            "best_mode": ["walk", "transit", "unreached"],
            "best_s": [0, 901, None],
            "walk_s": [0, None, None],
            "transit_s": [None, 901, None],
        }
    )
    cells.to_parquet(folder / "cells.parquet")
    records = []
    for m in (15, 30, 45, 60):
        for mode, amount in [
            ("walk_only", 10),
            ("via_transit", 40 if m > 15 else 0),
            ("combined", 50 if m > 15 else 10),
        ]:
            records.append(
                {"minutes": m, "mode": mode, "residents": amount, "city_residents": amount}
            )
    pd.DataFrame(records).to_csv(folder / "coverage.csv", index=False)
    return folder


def test_exports(tmp_path):
    out = tmp_path / "results"
    df = build([make_grid(tmp_path / "a"), make_grid(tmp_path / "b", 2)], out)
    assert len(df) == 24
    assert df[df.area == "extent"].new_residents.tolist() == [10, 40, 0, 0] * 2
    assert df[df.area == "city"].share_pct.tolist() == [20, 100, 100, 100] * 2
    assert len(pd.read_csv(out / "curves.csv")) == 121 * 9 * 2
    assert len(list(out.glob("*.svg"))) == 6
    ElementTree.parse(out / "a_city.svg")
    targets = pd.read_csv(out / "targets.csv")
    assert targets.loc[targets.status == "not_reached", "seconds"].isna().all()


def test_incompatible_window(tmp_path):
    with pytest.raises(ValueError, match="Incompatible"):
        build(
            [make_grid(tmp_path / "a"), make_grid(tmp_path / "b", 1, "07:45:00")],
            tmp_path / "results",
        )


def test_wrong_totals(tmp_path):
    grid = make_grid(tmp_path / "a")
    path = grid / "coverage.csv"
    df = pd.read_csv(path)
    df.loc[0, "residents"] = 99
    df.to_csv(path, index=False)
    with pytest.raises(ValueError, match="Coverage"):
        build([grid], tmp_path / "results")
