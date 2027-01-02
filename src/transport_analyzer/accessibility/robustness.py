"""Audit screening thresholds, adjacency and study-boundary exposure."""

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

import geopandas as gpd
import numpy as np
import pandas as pd
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

from transport_analyzer.accessibility.clusters import BUDGETS, rook


def components(p, edges, mask):
    a, b = edges
    keep = mask[a] & mask[b]
    graph = coo_matrix((np.ones(keep.sum()), (a[keep], b[keep])), shape=(len(p), len(p)))
    labels = connected_components(graph, directed=False)[1]
    q = p.loc[mask, ["point_idx", "population", "edge_pop"]].copy()
    q["component"] = labels[mask]
    groups = q.groupby("component").agg(
        residents=("population", "sum"),
        anchor=("point_idx", "min"),
        edge_residents=("edge_pop", "sum"),
        cells=("population", "size"),
    )
    groups = groups.sort_values(["residents", "anchor"], ascending=[False, True])
    groups["rank"] = np.arange(1, len(groups) + 1)
    return groups, labels


def audit(cells, meta, boundary):
    p = cells.reset_index(drop=True).copy()
    n = meta["scenarios"]
    speed = meta["walking_speed_kmh"]
    if (
        p.empty
        or p.crs.to_epsg() != 2180
        or n <= 0
        or not 0 < speed < float("inf")
        or not p.point_idx.is_unique
        or p.point_idx.isna().any()
        or not p.population.ge(0).all()
        or not (p.population % 1 == 0).all()
        or not p.is_valid.all()
        or p.is_empty.any()
    ):
        raise ValueError("Invalid input grid or scenario metadata")
    centroids = p.geometry.centroid
    if (
        boundary.geom_type not in ("Polygon", "MultiPolygon")
        or not boundary.is_valid
        or not centroids.covered_by(boundary.buffer(1)).all()
    ):
        raise ValueError("Invalid study boundary")
    distance = centroids.distance(boundary.boundary)
    p["population"] = p.population.astype("int64")
    a, b = p.sindex.query(p.geometry, predicate="touches")
    edges = {"rook": rook(p), "queen": (a[a < b], b[a < b])}
    rows = []
    details = []
    for m in BUDGETS:
        p["edge_pop"] = p.population.where(distance <= m * speed * 1000 / 60, 0)
        hits = p[f"hits_{m}"].astype("int64")
        band = p[f"class_{m}"]
        walk = band.isin(["none", "very_low", "low", "moderate", "high", "all"])
        if (
            not hits.between(0, n).all()
            or not hits.eq(p[f"hits_{m}"]).all()
            or not band.isin(["none", "low", "very_low"]).eq(walk & (2 * hits < n)).all()
        ):
            raise ValueError("Inconsistent screening threshold")
        for kind, cut in [("schedule", 25), ("schedule", 50), ("schedule", 75), ("no_link", 0)]:
            selected = walk & (100 * hits < cut * n) if cut else band.eq("no_link")
            mask = (selected & p.population.gt(0)).to_numpy(dtype=bool)
            variants = {}
            for adjacency, ab in edges.items():
                group, labels = components(p, ab, mask)
                variants[adjacency] = (group, labels)
                rows.append(
                    {
                        "minutes": m,
                        "kind": kind,
                        "cut_pct": cut or None,
                        "adjacency": adjacency,
                        "clusters": len(group),
                        "residents": int(group.residents.sum()),
                        "largest": int(group.residents.max()) if len(group) else 0,
                        "top10": int(group.residents.head(10).sum()),
                        "edge_residents": int(group.edge_residents.sum()),
                    }
                )
            if cut not in (0, 50) or not mask.any():
                continue
            base, r = variants["rook"]
            queen, q = variants["queen"]
            link = pd.DataFrame(
                {
                    "r": r[mask],
                    "q": q[mask],
                    "strict": np.where(
                        4 * hits.to_numpy()[mask] < n, p.population.to_numpy()[mask], 0
                    ),
                }
            )
            by = link.groupby("r")
            if not by.q.nunique().eq(1).all():
                raise ValueError("Queen adjacency split a rook component")
            base = base.copy()
            base["cluster_id"] = f"{m}_{kind}_" + base.anchor.astype(str)
            base["queen_rank"] = by.q.first().map(queen["rank"])
            base["queen_residents"] = by.q.first().map(queen.residents)
            base["rook_share_pct"] = 100 * base.residents / base.queen_residents
            base["edge_pct"] = 100 * base.edge_residents / base.residents
            base["strict_pct"] = 100 * by.strict.sum() / base.residents if cut else np.nan
            details.append(base.reset_index(drop=True))
    return pd.DataFrame(rows), pd.concat(details, ignore_index=True) if details else None


def build(source, boundary, root):
    meta = json.loads((source / "summary.json").read_text(encoding="utf-8"))
    screening = source.parent.parent / "screening" / meta["screening_build"]
    cells = gpd.read_file(screening / "screening.gpkg", layer="cells")
    shape = gpd.read_file(boundary).to_crs(2180).geometry.union_all()
    table, detail = audit(cells, meta, shape)
    ref = pd.read_csv(source / "totals.csv")
    keys = ["minutes", "kind", "clusters", "residents"]
    baseline = table[(table.adjacency == "rook") & (table.cut_pct.fillna(0).isin([0, 50]))]
    if sorted(map(tuple, baseline[keys].values)) != sorted(map(tuple, ref[keys].values)):
        raise ValueError("Sprint 7.6 totals disagree")
    if detail is not None:
        layer = gpd.read_file(source / "clusters.gpkg", layer="clusters")
        full = layer.merge(
            detail, on="cluster_id", how="outer", validate="1:1", suffixes=("", "_check")
        )
        if not (
            full.residents.eq(full.residents_check)
            & full.rank_pop.eq(full["rank"])
            & full.cells.eq(full.cells_check)
            & full.anchor.eq(full.anchor_check)
        ).all():
            raise ValueError("Sprint 7.6 ranking disagrees")
        full = full.drop(columns=["rank", "cells_check", "anchor_check", "residents_check"])
    root.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=root) as tmp:
        out = Path(tmp) / "result"
        out.mkdir()
        table.to_csv(out / "sensitivity.csv", index=False, float_format="%.0f")
        if detail is not None:
            full.drop(columns="geometry").to_csv(
                out / "audit.csv", index=False, float_format="%.4f"
            )
            full.to_file(
                out / "audit.gpkg", layer="audit", driver="GPKG", index=False, engine="pyogrio"
            )
        meta.update(
            cluster_build=source.name,
            boundary=boundary.name,
            thresholds_pct=[25, 50, 75],
            adjacency_variants=["rook", "queen"],
        )
        (out / "summary.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
        return out.rename(root / datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--clusters", type=Path, required=True)
    parser.add_argument(
        "--boundary", type=Path, default=Path("data/raw/georoute/analysis_boundary.gpkg")
    )
    parser.add_argument("--out", type=Path, default=Path("data/reports/robustness"))
    args = parser.parse_args()
    print("Saved", build(args.clusters, args.boundary, args.out))


if __name__ == "__main__":
    main()
