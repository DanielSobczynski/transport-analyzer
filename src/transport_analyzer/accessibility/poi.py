"""Measure reachable POIs, service diversity and exact nearest destination times."""

import argparse
import json
import tomllib
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

import geopandas as gpd
import pandas as pd

from transport_analyzer.accessibility.grid import LIMITS, MODES, classify
from transport_analyzer.gtfs.time import service_seconds


def normalize(value):
    return "_".join(value.casefold().replace("-", " ").split())


def mapping(groups):
    result = {}
    for group, categories in groups.items():
        if group == "unmapped" or not isinstance(categories, list):
            raise ValueError("Invalid group configuration")
        for value in categories:
            key = normalize(value)
            if not key or key in result:
                raise ValueError(f"Empty or duplicate category: {value}")
            result[key] = group
    return result


def prepare(poi, meta, groups):
    horizon = service_seconds(meta["deadline"]) - service_seconds(meta["start"])
    if horizon < 3600 or len(poi) != meta["poi"] or poi.empty:
        raise ValueError("Invalid horizon or POI count")
    for key in ("poi_id", "point_idx"):
        if not poi[key].is_unique or poi[key].isna().any():
            raise ValueError(f"Invalid {key}")
    if poi.in_city.isna().any() or not poi.in_city.isin([True, False]).all():
        raise ValueError("Invalid city flags")
    frame = classify(poi, horizon)
    frame["in_city"] = frame.in_city.astype(bool)
    frame["category"] = frame.category.astype("string").map(normalize, na_action="ignore")
    if frame.category.isna().any() or frame.category.eq("").any():
        raise ValueError("Empty category")
    frame["group"] = frame.category.map(mapping(groups)).fillna("unmapped")
    frame["service"] = ~frame.group.isin(["transport", "unmapped"])
    return frame


def rank(frame, field, k):
    ordered = frame.dropna(subset=[field]).sort_values([field, "point_idx"])
    result = []
    for n in sorted({1, k}):
        row = {
            "rank": n,
            "status": "insufficient_supply" if len(frame) < n else "not_reached",
            "seconds": None,
            "point_idx": None,
            "poi_id": None,
        }
        if len(ordered) >= n:
            item = ordered.iloc[n - 1]
            row.update(
                status="reached",
                seconds=int(item[field]),
                point_idx=int(item.point_idx),
                poi_id=str(item.poi_id),
            )
        result.append(row)
    return result


def analyze(poi, coverage, k):
    if k < 1:
        raise ValueError("k must be positive")
    counts, nearest, diversity = [], [], []
    for area, frame in (
        ("extent", poi),
        ("city", poi[poi.in_city]),
        ("outside_city", poi[~poi.in_city]),
    ):
        services = frame[frame.service]
        for mode, field in MODES.items():
            key = {"area": area, "mode": mode}
            for cat, part in frame.groupby("category", observed=True):
                base = {**key, "category": cat, "group": part.group.iloc[0], "total": len(part)}
                nearest.extend({**base, **r} for r in rank(part, field, k))
                for m in LIMITS:
                    n = int(part[field].le(m * 60).sum())
                    counts.append(
                        {**base, "minutes": m, "reached": n, "share_pct": 100 * n / len(part)}
                    )
            for m in LIMITS:
                hit = frame[frame[field].le(m * 60).fillna(False)]
                ref = coverage.loc[(mode, m)]
                expected = {
                    "extent": ref.poi,
                    "city": ref.city_poi,
                    "outside_city": ref.poi - ref.city_poi,
                }
                if len(hit) != expected[area]:
                    raise ValueError(f"Coverage mismatch for {area}, {mode}, {m} min")
                available = hit[hit.service]
                diversity.append(
                    {
                        **key,
                        "minutes": m,
                        "all_poi": len(hit),
                        "transport": int(hit.group.eq("transport").sum()),
                        "unmapped": int(hit.group.eq("unmapped").sum()),
                        "service_poi": len(available),
                        "service_categories": available.category.nunique(),
                        "total_categories": services.category.nunique(),
                        "service_groups": available.group.nunique(),
                        "total_groups": services.group.nunique(),
                    }
                )
    ranked = pd.DataFrame(nearest)
    for col in ("seconds", "point_idx"):
        ranked[col] = ranked[col].astype("Int64")
    return pd.DataFrame(counts), ranked, pd.DataFrame(diversity)


def build(grid, config, k, out):
    meta = json.loads((grid / "summary.json").read_text(encoding="utf-8"))
    groups = tomllib.loads(config.read_text(encoding="utf-8"))["groups"]
    raw = gpd.read_file(
        grid / "accessibility.gpkg", layer="poi", engine="pyogrio", ignore_geometry=True
    )
    poi = prepare(raw, meta, groups)
    coverage = pd.read_csv(grid / "coverage.csv").set_index(
        ["mode", "minutes"], verify_integrity=True
    )
    counts, nearest, diversity = analyze(poi, coverage, k)
    inventory = (
        poi.groupby(["category", "group", "service"], observed=True)
        .agg(total=("poi_id", "size"), city=("in_city", "sum"))
        .reset_index()
    )
    out.mkdir()
    for name, table in (
        ("inventory", inventory),
        ("categories", counts),
        ("nearest", nearest),
        ("diversity", diversity),
    ):
        table.to_csv(
            out / f"{name}.csv", index=False, encoding="utf-8-sig", float_format="%.4f"
        )
    unknown = sorted(poi.loc[poi.group == "unmapped", "category"].unique().tolist())
    summary = {
        "grid": grid.name,
        "source": meta,
        "k": k,
        "groups": groups,
        "unmapped_categories": unknown,
        "service_poi": int(poi.service.sum()),
        "transport_poi": int(poi.group.eq("transport").sum()),
        "unmapped_poi": int(poi.group.eq("unmapped").sum()),
    }
    (out / "summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return diversity[(diversity["mode"] == "combined") & (diversity.area == "extent")], unknown


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--grid", type=Path, required=True)
    parser.add_argument("--config", type=Path, default=Path("config/poi_groups.toml"))
    parser.add_argument("--k", type=int, default=5)
    args = parser.parse_args()
    parent = Path("data/reports/accessibility/poi")
    parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=parent) as tmp:
        out = Path(tmp) / "result"
        table, unknown = build(args.grid, args.config, args.k, out)
        saved = out.rename(parent / datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ"))
    print(table.to_string(index=False))
    if unknown:
        print("Review unmapped categories in inventory.csv:", ", ".join(unknown))
    print("Saved", saved)


if __name__ == "__main__":
    main()
