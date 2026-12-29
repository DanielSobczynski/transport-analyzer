"""Measure time savings and additional destination population from a grid export."""

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

import geopandas as gpd
import numpy as np
import pandas as pd

from transport_analyzer.accessibility.grid import LIMITS, MODES
from transport_analyzer.accessibility.population import AREAS, load

BANDS = (
    "walk_best",
    "up_to_10",
    "10_to_20",
    "20_to_30",
    "over_30",
    "transit_only",
    "unreached",
)


def gains(cells):
    result = cells.copy()
    # Null walking labels remain unknown even if transit provides a finite time.
    saved = result.walk_s.astype("Int64") - result.best_s.astype("Int64")
    if saved.lt(0).any():
        raise ValueError("Negative time savings")
    result["saved_s"] = saved
    result["saved_min"] = saved.astype("Float64") / 60
    seconds = saved.to_numpy(dtype=float, na_value=np.inf)
    result["gain_band"] = np.select(
        [
            seconds == 0,
            seconds <= 600,
            seconds <= 1200,
            seconds <= 1800,
            np.isfinite(seconds),
            result.best_s.notna(),
        ],
        BANDS[:-1],
        default=BANDS[-1],
    )
    for m in LIMITS:
        best = result.best_s.le(m * 60).fillna(False)
        walk = result.walk_s.le(m * 60).fillna(False)
        result[f"new_{m}"] = best & ~walk
    return result


def summarize(frame, coverage):
    thresholds, bands = [], []
    for area, part in zip(
        AREAS, (frame[frame.in_city], frame[~frame.in_city], frame), strict=True
    ):
        pop = part.population.astype("int64")
        for band in BANDS:
            mask = part.gain_band.eq(band)
            bands.append(
                {
                    "area": area,
                    "gain_band": band,
                    "cells": int(mask.sum()),
                    "residents": int(pop[mask].sum()),
                }
            )
        for m in LIMITS:
            counts = {}
            for mode, col in MODES.items():
                ref = coverage.loc[(mode, m)]
                expected = {
                    "extent": ref.residents,
                    "city": ref.city_residents,
                    "outside_city": ref.residents - ref.city_residents,
                }
                counts[mode] = int(pop[part[col].le(m * 60).fillna(False)].sum())
                if counts[mode] != expected[area]:
                    raise ValueError(f"Coverage mismatch for {area} / {mode} at {m} minutes")
            new = part[f"new_{m}"]
            extra = int(pop[new].sum())
            if extra != counts["combined"] - counts["walk_only"]:
                raise ValueError("Inconsistent additional coverage")
            reachable = part.best_s.le(m * 60).fillna(False)
            comparable = reachable & part.saved_s.notna()
            base = int(pop[comparable].sum())
            weighted = int((pop[comparable] * part.loc[comparable, "saved_s"]).sum())
            thresholds.append(
                {
                    "area": area,
                    "minutes": m,
                    "walk_residents": counts["walk_only"],
                    "combined_residents": counts["combined"],
                    "extra_residents": extra,
                    "extra_share_pct": 100 * extra / counts["combined"]
                    if counts["combined"]
                    else None,
                    "comparable_residents": base,
                    "transit_only_residents": int(pop[reachable & part.walk_s.isna()].sum()),
                    "weighted_saved_min": weighted / (60 * base) if base else None,
                }
            )
    return pd.DataFrame(thresholds), pd.DataFrame(bands)


def build(grid, out):
    meta, cells, coverage, horizon = load(grid)
    geo = gpd.read_parquet(grid / "cells.parquet", columns=["grid_id", "point_idx", "geometry"])
    if (
        geo.crs is None
        or geo.crs.to_epsg() != 2180
        or not geo.is_valid.all()
        or geo.is_empty.any()
        or not geo.geom_type.isin(["Polygon", "MultiPolygon"]).all()
    ):
        raise ValueError("Invalid grid geometry")
    frame = geo.merge(gains(cells), on="grid_id", validate="one_to_one")
    thresholds, bands = summarize(frame, coverage)
    out.mkdir()
    frame.to_parquet(out / "gain.parquet", index=False)
    frame.to_file(out / "gain.gpkg", layer="gain", driver="GPKG", engine="pyogrio", index=False)
    thresholds.to_csv(out / "thresholds.csv", index=False, float_format="%.4f")
    bands.to_csv(out / "bands.csv", index=False)
    summary = {
        "grid": grid.name,
        "source": meta,
        "horizon_s": horizon,
        "limits_min": LIMITS,
        "weighted_base": "Destinations within budget with a finite walking time in the full window, including zero savings",
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return thresholds


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--grid", type=Path, required=True)
    args = parser.parse_args()
    parent = Path("data/reports/accessibility/gain")
    parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=parent) as tmp:
        out = Path(tmp) / "result"
        table = build(args.grid, out)
        saved = out.rename(parent / datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ"))
    print(table.loc[table.area == "extent"].round(3).to_string(index=False))
    print("Saved", saved)


if __name__ == "__main__":
    main()
