"""Population-weighted first-boarding availability across a matched scenario sample."""

import argparse
import json
from datetime import UTC, datetime
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory

import geopandas as gpd
import pandas as pd

from transport_analyzer.accessibility.coverage import BUDGETS, GROUPS


def pct(a, b):
    return 100 * a / b if b else None


def gini(hist):
    """Weighted pair differences accumulated once in increasing hit order."""
    mass = score = distance = 0
    for value, weight in sorted(hist.items()):
        distance += weight * (value * mass - score)
        mass += weight
        score += weight * value
    return distance / (mass * score) if score else None


def measure(p, m, n):
    pop = p.population
    hits = p[f"hits_{m}"]
    flag = p[f"sample_{m}"]
    walk = flag.isin(["all", "some", "none"])
    hist = {int(k): int(v) for k, v in pop[walk].groupby(hits[walk]).sum().items()}
    total = int(pop.sum())
    covered = sum(hist.values())
    successes = sum(k * v for k, v in hist.items())
    result = {
        "minutes": m,
        "residents": total,
        "walk_covered": covered,
        "mean_pct": pct(successes, total * n),
        "among_walk_pct": pct(successes, covered * n),
        "all_pct": pct(hist.get(n, 0), total),
        "some_pct": pct(covered - hist.get(n, 0) - hist.get(0, 0), total),
        "none_pct": pct(hist.get(0, 0), total),
        "walk_gap_pp": pct(total - covered, total),
        "schedule_gap_pp": pct(covered * n - successes, total * n),
        "gini_walk": gini(hist),
        "successful_person_scenarios": successes,
    }
    for k in ("alternative_only", "no_link", "unsnapped"):
        result[k] = int(pop[flag == k].sum())
    return result, hist


def evaluate(p, table, meta):
    n = meta["scenarios"]
    expected = set(product(meta["days"], meta["starts"]))
    if not n or len(expected) != n or len(table) != n * len(GROUPS) * len(BUDGETS):
        raise ValueError("Incomplete scenario set")
    if (
        p.empty
        or p.point_idx.isna().any()
        or not p.point_idx.is_unique
        or not p["area"].isin(GROUPS[1:]).all()
    ):
        raise ValueError("Invalid point identifiers or areas")
    if p.population.isna().any() or (p.population < 0).any() or (p.population % 1 != 0).any():
        raise ValueError("Invalid population")
    previous = 0
    metrics = []
    distribution = []
    for m in BUDGETS:
        h = p[f"hits_{m}"]
        flag = p[f"sample_{m}"]
        if h.isna().any() or (h % 1 != 0).any() or (h < previous).any() or (h > n).any():
            raise ValueError("Invalid or decreasing hits")
        previous = h
        predicted = p[f"status_{m}"].copy()
        walk = predicted.eq("covered")
        predicted.loc[walk] = "some"
        predicted.loc[walk & h.eq(0)] = "none"
        predicted.loc[walk & h.eq(n)] = "all"
        if (
            not flag.isin(
                ["all", "some", "none", "unsnapped", "alternative_only", "no_link"]
            ).all()
            or predicted.isna().any()
            or (flag != predicted).any()
            or (h[~walk] > 0).any()
        ):
            raise ValueError("Inconsistent sample flags")
        for area in GROUPS:
            q = p if area == "study_area" else p.loc[p["area"] == area]
            result, hist = measure(q, m, n)
            rows = table.loc[(table.area == area) & (table.minutes == m)]
            if (
                set(zip(rows.day, rows.start, strict=True)) != expected
                or not rows.day.map(meta["days"]).eq(rows.date).all()
            ):
                raise ValueError("Mismatched dates or departures")
            if (
                not rows.residents.eq(result["residents"]).all()
                or not rows.walk_covered.eq(result["walk_covered"]).all()
                or rows.boardable.isna().any()
                or rows.boardable.sum() != result["successful_person_scenarios"]
            ):
                raise ValueError("Population or person-scenario totals disagree")
            metrics.append({"area": area, **result})
            for k in range(n + 1):
                distribution.append(
                    {"area": area, "minutes": m, "hits": k, "residents": hist.get(k, 0)}
                )
    return pd.DataFrame(metrics), pd.DataFrame(distribution)


def edge_check(p, boundary, meta):
    shape = gpd.read_file(boundary).to_crs(2180).geometry.union_all()
    if shape.is_empty or not shape.is_valid or p.crs.to_epsg() != 2180:
        raise ValueError("Check boundary or point CRS")
    outside = p.loc[p["area"] == "outside_city"]
    if not outside.geometry.covered_by(shape.buffer(1)).all():
        raise ValueError("Demand points outside supplied analysis extent")
    distance = outside.geometry.distance(shape.boundary)
    records = []
    for m in BUDGETS:
        radius = m * meta["walking_speed_kmh"] * 1000 / 60
        for label, mask in [("edge", distance <= radius), ("interior", distance > radius)]:
            row, _ = measure(outside.loc[mask], m, meta["scenarios"])
            records.append({"band": label, "radius_m": radius, **row})
    return pd.DataFrame(records)


def build(source, root, boundary=None):
    meta = json.loads((source / "summary.json").read_text(encoding="utf-8"))
    p = gpd.read_file(source / "persistence.gpkg", layer="demand")
    table = pd.read_csv(source / "comparison.csv")
    metrics, hist = evaluate(p, table, meta)
    root.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=root) as tmp:
        out = Path(tmp) / "result"
        out.mkdir()
        metrics.to_csv(out / "equity.csv", index=False, float_format="%.6f")
        hist.to_csv(out / "distribution.csv", index=False)
        if boundary is not None:
            edge_check(p, boundary, meta).to_csv(
                out / "edge.csv", index=False, float_format="%.6f"
            )
        meta.update(temporal_build=source.name, boundary=boundary.name if boundary else None)
        (out / "summary.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
        return out.rename(root / datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--temporal", required=True, type=Path)
    parser.add_argument("--boundary", type=Path)
    parser.add_argument("--out", type=Path, default=Path("data/reports/equity"))
    args = parser.parse_args()
    saved = build(args.temporal, args.out, args.boundary)
    print((saved / "equity.csv").read_text(encoding="utf-8"))
    print("Saved", saved)


if __name__ == "__main__":
    main()
