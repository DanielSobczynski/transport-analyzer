"""Classify sampled first-boarding availability on the original population grid."""

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET

import geopandas as gpd
import pandas as pd

from transport_analyzer.accessibility.equity import BUDGETS, GROUPS, evaluate, pct

BANDS = {
    "none": ("0% with walking access", "#b2182b"),
    "very_low": ("Above 0%, below 25%", "#ef6548"),
    "low": ("25% to below 50%", "#fdb863"),
    "moderate": ("50% to below 75%", "#d9ef8b"),
    "high": ("75% to below 100%", "#66c2a5"),
    "all": ("100% of sampled departures", "#00695c"),
    "no_link": ("No walk within budget", "#49243c"),
    "alternative_only": ("Alternative connection only", "#8670bb"),
    "unsnapped": ("Unmatched point", "#9299a1"),
}


def classify(points, n):
    if n <= 0:
        raise ValueError("Empty sample")
    p = points.copy()
    for m in BUDGETS:
        hits = p[f"hits_{m}"]
        label = p[f"sample_{m}"].copy()
        some = label.eq("some")
        label.loc[some] = "very_low"
        for k, name in enumerate(("low", "moderate", "high"), 1):
            label.loc[some & (4 * hits >= k * n)] = name
        if not label.isin(BANDS).all():
            raise ValueError("Unknown availability status")
        p[f"class_{m}"] = label
        p[f"pct_{m}"] = (100.0 * hits / n).where(p[f"status_{m}"].eq("covered"))
    return p


def join_grid(p, grid):
    if grid.grid_id.isna().any() or not grid.grid_id.is_unique or len(p) != len(grid):
        raise ValueError("Invalid grid identifiers or size")
    for frame, types in [(p, ["Point"]), (grid, ["Polygon", "MultiPolygon"])]:
        if (
            frame.crs is None
            or frame.crs.to_epsg() != 2180
            or not frame.geom_type.isin(types).all()
            or not frame.is_valid.all()
            or frame.is_empty.any()
        ):
            raise ValueError("Invalid geometry or CRS")
    # Sprint 7.3 retains point_idx but omits grid_id. Never assume row order.
    cells = grid[["grid_id", "population", "in_city", "geometry"]].reset_index(drop=True)
    match = gpd.sjoin(
        p[["point_idx", "geometry"]], cells[["geometry"]], how="left", predicate="within"
    )
    if (
        len(match) != len(p)
        or match.index_right.isna().any()
        or not match.index_right.is_unique
    ):
        raise ValueError("Expected one demand point per cell")
    q = p.set_index("point_idx").loc[match.sort_values("index_right").point_idx].reset_index()
    if (
        not q.population.eq(cells.population).all()
        or not q["area"].eq("city").eq(cells.in_city).all()
        or (q.geometry.distance(cells.geometry.centroid) > 1).any()
    ):
        raise ValueError("Grid attributes or centroids disagree")
    return cells.join(q.drop(columns=["geometry", "population", "in_city"], errors="ignore"))


def summarize(p):
    rows = []
    for area in GROUPS:
        q = p if area == "study_area" else p.loc[p["area"] == area]
        total = int(q.population.sum())
        for m in BUDGETS:
            counts = q.groupby(f"class_{m}").population.sum()
            if counts.sum() != total:
                raise ValueError("Population imbalance")
            for name in BANDS:
                residents = int(counts.get(name, 0))
                rows.append(
                    {
                        "area": area,
                        "minutes": m,
                        "band": name,
                        "residents": residents,
                        "share_pct": pct(residents, total),
                    }
                )
    return pd.DataFrame(rows)


def style(path, minutes):
    root = ET.Element("qgis", version="3.34.0", styleCategories="Symbology")
    renderer = ET.SubElement(
        root, "renderer-v2", type="categorizedSymbol", attr=f"class_{minutes}"
    )
    cats = ET.SubElement(renderer, "categories")
    symbols = ET.SubElement(renderer, "symbols")
    for i, (name, (label, color)) in enumerate(BANDS.items()):
        ET.SubElement(
            cats,
            "category",
            value=name,
            label=label,
            symbol=str(i),
            render="true",
            type="string",
        )
        symbol = ET.SubElement(symbols, "symbol", type="fill", name=str(i), alpha="1")
        layer = ET.SubElement(symbol, "layer", {"class": "SimpleFill", "enabled": "1"})
        opts = ET.SubElement(layer, "Option", type="Map")
        rgba = ",".join(map(str, bytes.fromhex(color[1:]))) + ",255"
        for key, value in [("color", rgba), ("style", "solid"), ("outline_style", "no")]:
            ET.SubElement(opts, "Option", name=key, value=value, type="QString")
    ET.indent(root)
    ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)


def build(source, grid, root):
    meta = json.loads((source / "summary.json").read_text(encoding="utf-8"))
    p = gpd.read_file(source / "persistence.gpkg", layer="demand")
    metrics, hist = evaluate(p, pd.read_csv(source / "comparison.csv"), meta)
    cells = join_grid(classify(p, meta["scenarios"]), gpd.read_parquet(grid))
    table = summarize(cells)
    meta.update(
        temporal_build=source.name,
        grid=grid.name,
        bands=BANDS,
        indicator="sampled_first_boarding",
    )
    root.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=root) as tmp:
        out = Path(tmp) / "result"
        out.mkdir()
        table.to_csv(out / "classes.csv", index=False, float_format="%.6f")
        metrics.to_csv(out / "equity.csv", index=False, float_format="%.6f")
        hist.to_csv(out / "distribution.csv", index=False)
        cells.to_file(
            out / "screening.gpkg", layer="cells", driver="GPKG", engine="pyogrio", index=False
        )
        for minutes in BUDGETS:
            style(out / f"screening_{minutes}.qml", minutes)
        (out / "summary.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
        return out.rename(root / datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--temporal", required=True, type=Path)
    parser.add_argument(
        "--grid", type=Path, default=Path("data/raw/georoute/population_125m.parquet")
    )
    parser.add_argument("--out", type=Path, default=Path("data/reports/screening"))
    args = parser.parse_args()
    saved = build(args.temporal, args.grid, args.out)
    print("Saved", saved)


if __name__ == "__main__":
    main()
