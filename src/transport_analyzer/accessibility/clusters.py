"""Find contiguous areas with limited first-boarding opportunities."""

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

import geopandas as gpd
import numpy as np
import pandas as pd
import shapely
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

from transport_analyzer.accessibility.screening import BANDS, BUDGETS, summarize

KINDS = {"schedule": ("none", "very_low", "low"), "no_link": ("no_link",)}


def rook(cells):
    """Use shared sides in the projected geometry, independent of grid rotation."""
    geom = cells.geometry.to_numpy()
    a, b = cells.sindex.query(cells.geometry, predicate="intersects")
    a, b = a[a < b], b[a < b]
    if not shapely.touches(geom[a], geom[b]).all():
        raise ValueError("Overlapping grid cells")
    side = shapely.relate_pattern(geom[a], geom[b], "F***1****")
    return a[side], b[side]


def analyse(cells, n):
    p = cells.sort_values("point_idx").reset_index(drop=True)
    if (
        p.empty
        or n < 1
        or p.crs is None
        or p.crs.to_epsg() != 2180
        or not p.geom_type.isin(["Polygon", "MultiPolygon"]).all()
        or not p.is_valid.all()
        or p.is_empty.any()
        or not p["area"].isin(["city", "outside_city"]).all()
        or not p.population.ge(0).all()
        or not (p.population % 1 == 0).all()
        or any(p[k].isna().any() or not p[k].is_unique for k in ("point_idx", "grid_id"))
    ):
        raise ValueError("Invalid screening grid")
    p["population"] = p.population.astype("int64")
    a, b = rook(p)
    totals = []
    parts = []
    for m in BUDGETS:
        band = p[f"class_{m}"]
        hits = p[f"hits_{m}"]
        walk = band.isin(["none", "very_low", "low", "moderate", "high", "all"])
        if (
            not band.isin(BANDS).all()
            or not hits.between(0, n).all()
            or not (hits % 1 == 0).all()
            or not band.isin(KINDS["schedule"]).eq(walk & (2 * hits < n)).all()
            or (hits[~walk] != 0).any()
        ):
            raise ValueError("Inconsistent screening labels or hits")
        for kind, bands in KINDS.items():
            active = (band.isin(bands) & p.population.gt(0)).to_numpy(dtype=bool)
            q = p.loc[active, ["population", "point_idx", "geometry"]].copy()
            mask = active[a] & active[b]
            graph = coo_matrix(
                (np.ones(mask.sum()), (a[mask], b[mask])), shape=(len(p), len(p))
            )
            _, labels = connected_components(graph, directed=False)
            q["component"] = labels[active]
            q["city_residents"] = q.population.where(p["area"].eq("city"), 0)
            q["missed"] = q.population * (n - hits[active].astype("int64"))
            totals.append(
                {
                    "minutes": m,
                    "kind": kind,
                    "clusters": q.component.nunique(),
                    "cells": len(q),
                    "residents": int(q.population.sum()),
                    "city_residents": int(q.city_residents.sum()),
                    "outside_residents": int(q.population.sum() - q.city_residents.sum()),
                }
            )
            if q.empty:
                continue
            groups = q.groupby("component")
            out = groups.agg(
                residents=("population", "sum"),
                city_residents=("city_residents", "sum"),
                cells=("point_idx", "size"),
                anchor=("point_idx", "min"),
                missed=("missed", "sum"),
            )
            out["outside_residents"] = out.residents - out.city_residents
            out["cluster_id"] = f"{m}_{kind}_" + out.anchor.astype(str)
            out["kind"] = kind
            out["minutes"] = m
            out["km2"] = out.cells * 125**2 / 1e6
            out["mean_pct"] = (
                100 * (1 - out.missed / (n * out.residents)) if kind == "schedule" else np.nan
            )
            out["missed_mean"] = out.missed / n if kind == "schedule" else np.nan
            out = out.sort_values(["residents", "anchor"], ascending=[False, True])
            out["rank_pop"] = np.arange(1, len(out) + 1)
            out["rank_gap"] = (
                out.missed.rank(method="first", ascending=False)
                if kind == "schedule"
                else np.nan
            )
            geo = q[["component", "geometry"]].dissolve(by="component")
            result = gpd.GeoDataFrame(
                out.drop(columns="missed"), geometry=geo.geometry, crs=p.crs
            )
            if result.residents.sum() != q.population.sum() or not result.is_valid.all():
                raise ValueError("Invalid cluster output")
            parts.append(result.reset_index(drop=True))
    return pd.DataFrame(totals), pd.concat(parts, ignore_index=True) if parts else None


def build(source, root):
    meta = json.loads((source / "summary.json").read_text(encoding="utf-8"))
    cells = gpd.read_file(source / "screening.gpkg", layer="cells")
    totals, clusters = analyse(cells, meta["scenarios"])
    keys = ["area", "minutes", "band"]
    expected = pd.read_csv(source / "classes.csv").set_index(keys).residents.sort_index()
    if not summarize(cells).set_index(keys).residents.sort_index().equals(expected):
        raise ValueError("Screening totals disagree")
    root.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=root) as tmp:
        out = Path(tmp) / "result"
        out.mkdir()
        totals.to_csv(out / "totals.csv", index=False)
        if clusters is not None:
            clusters.drop(columns="geometry").to_csv(
                out / "ranking.csv", index=False, float_format="%.6f"
            )
            clusters.to_file(
                out / "clusters.gpkg",
                layer="clusters",
                driver="GPKG",
                engine="pyogrio",
                index=False,
            )
        meta.update(
            screening_build=source.name,
            adjacency="rook",
            classes=KINDS,
            positive_population_only=True,
            has_clusters=clusters is not None,
        )
        (out / "summary.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
        return out.rename(root / datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--screening", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=Path("data/reports/clusters"))
    args = parser.parse_args()
    saved = build(args.screening, args.out)
    print((saved / "totals.csv").read_text(encoding="utf-8"))
    print("Saved", saved)


if __name__ == "__main__":
    main()
