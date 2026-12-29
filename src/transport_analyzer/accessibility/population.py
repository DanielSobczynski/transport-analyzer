"""Measure outbound cumulative population accessibility for one or more grid exports."""

import argparse
import json
from datetime import UTC, datetime
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd

from transport_analyzer.accessibility.grid import LIMITS, MODES, classify
from transport_analyzer.gtfs.time import service_seconds

TARGETS = (10, 25, 50, 75, 90)
AREAS = ("city", "outside_city", "extent")


def cumulative(frame, field, horizon):
    """Count resident arrivals by exact second. Keep missing destinations in the base."""
    total = int(frame.population.sum())
    if total <= 0:
        raise ValueError("Population denominator must be positive")
    reached = frame.loc[frame[field].notna()]
    bins = np.zeros(horizon + 1, dtype=np.int64)
    np.add.at(
        bins, reached[field].to_numpy(dtype=int), reached.population.to_numpy(dtype=np.int64)
    )
    counts = bins.cumsum()
    targets = {}
    for pct in TARGETS:
        minimum = (total * pct + 99) // 100
        index = int(np.searchsorted(counts, minimum))
        targets[pct] = index if index <= horizon else None
    return total, counts, targets


def load(folder):
    meta = json.loads((folder / "summary.json").read_text(encoding="utf-8"))
    horizon = service_seconds(meta["deadline"]) - service_seconds(meta["start"])
    if horizon < 3600:
        raise ValueError("Expected at least 60 minutes")
    columns = ["grid_id", "population", "in_city", "source_year", "best_mode", *MODES.values()]
    cells = pd.read_parquet(folder / "cells.parquet", columns=columns)
    if (
        len(cells) != meta["cells"]
        or cells.population.sum() != meta["residents"]
        or cells[columns[:4]].isna().any().any()
        or not cells.grid_id.is_unique
        or not pd.api.types.is_integer_dtype(cells.population)
        or (cells.population < 0).any()
        or not pd.api.types.is_bool_dtype(cells.in_city)
    ):
        raise ValueError("Invalid population grid")
    coverage = pd.read_csv(folder / "coverage.csv").set_index(
        ["mode", "minutes"], verify_integrity=True
    )
    return meta, classify(cells, horizon), coverage, horizon


def indicators(folder, meta, cells, coverage, horizon):
    curves, thresholds, targets = [], [], []
    for area, frame in zip(
        AREAS, (cells[cells.in_city], cells[~cells.in_city], cells), strict=True
    ):
        for mode, field in MODES.items():
            total, counts, times = cumulative(frame, field, horizon)
            key = {
                "grid": folder.name,
                "origin_idx": meta["origin_idx"],
                "area": area,
                "mode": mode,
                "population": total,
            }
            for pct, sec in times.items():
                targets.append(
                    {
                        **key,
                        "target_pct": pct,
                        "seconds": sec,
                        "status": "reached" if sec is not None else "not_reached",
                    }
                )
            for minute in range(horizon // 60 + 1):
                n = int(counts[minute * 60])
                row = {**key, "minutes": minute, "residents": n, "share_pct": 100 * n / total}
                curves.append(row)
                if minute in LIMITS:
                    ref = coverage.loc[(mode, minute)]
                    expected = {
                        "city": ref.city_residents,
                        "extent": ref.residents,
                        "outside_city": ref.residents - ref.city_residents,
                    }
                    if n != expected[area]:
                        raise ValueError(
                            f"Coverage mismatch at {minute} min for {area} / {mode}"
                        )
                    previous = int(counts[(minute - 15) * 60]) if minute > 15 else 0
                    thresholds.append({**row, "new_residents": n - previous})
    return curves, thresholds, targets


def chart(curves, area, meta):
    """Render minute samples as a portable SVG without external resources."""
    colors = {"walk_only": "#b95d20", "via_transit": "#5563bd", "combined": "#007868"}
    end = max(r["minutes"] for r in curves)
    title = escape(
        f"{area.replace('_', ' ').title()} · origin {meta['origin_idx']} · {meta['date']} · {meta['start']}"
    )
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 840 470" font-family="sans-serif" font-size="14" fill="#193044">',
        '<rect width="840" height="470" fill="white"/>',
        '<text x="32" y="36" font-size="22" font-weight="bold">Share of residents within reach</text>',
        f'<text x="32" y="63">{title}</text>',
    ]
    for pct in range(0, 101, 20):
        y = 376 - 2.6 * pct
        parts.append(
            f'<path d="M75 {y}h720" stroke="#d8e2eb"/><text x="65" y="{y + 5}" text-anchor="end">{pct}%</text>'
        )
    for m in range(0, end + 1, 15):
        parts.append(f'<text x="{75 + 720 * m / end}" y="400" text-anchor="middle">{m}</text>')
    for i, (mode, color) in enumerate(colors.items()):
        pts = " ".join(
            f"{75 + 720 * r['minutes'] / end:.2f},{376 - 2.6 * r['share_pct']:.2f}"
            for r in curves
            if r["area"] == area and r["mode"] == mode
        )
        dash = 'stroke-dasharray="6 4"' if mode == "combined" else ""
        parts.append(
            f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="3" {dash}/>'
        )
        parts.append(
            f'<text x="{75 + 210 * i}" y="94" fill="{color}" font-weight="bold">{mode.replace("_", " ").title()}</text>'
        )
    parts.append(
        '<text x="435" y="430" text-anchor="middle">Travel time budget (minutes)</text>'
    )
    parts.append(
        f'<text x="32" y="458" font-size="11">{escape(meta["attribution"])}</text></svg>'
    )
    return "\n".join(parts)


def build(folders, out):
    if not folders or len({p.name for p in folders}) != len(folders):
        raise ValueError("Choose distinct grid folders")
    baseline = None
    all_curves, all_thresholds, all_targets, sources = [], [], [], []
    out.mkdir()
    for folder in folders:
        meta, cells, coverage, horizon = load(folder)
        signature = tuple(
            meta[k] for k in ("snapshot", "access_build", "date", "start", "deadline")
        )
        base = cells.set_index("grid_id")[["population", "in_city", "source_year"]].sort_index()
        if baseline is None:
            baseline = (signature, base)
        elif baseline[0] != signature or not baseline[1].equals(base):
            raise ValueError("Incompatible time window, build or population grid")
        curves, thresholds, targets = indicators(folder, meta, cells, coverage, horizon)
        all_curves.extend(curves)
        all_thresholds.extend(thresholds)
        all_targets.extend(targets)
        sources.append({"grid": folder.name, **meta})
        for area in AREAS:
            (out / f"{folder.name}_{area}.svg").write_text(
                chart(curves, area, meta), encoding="utf-8"
            )
    metrics = pd.DataFrame(all_thresholds)
    targets = pd.DataFrame(all_targets)
    targets["seconds"] = targets.seconds.astype("Int64")
    for name, table in (
        ("thresholds", metrics),
        ("curves", pd.DataFrame(all_curves)),
        ("targets", targets),
    ):
        table.to_csv(out / f"{name}.csv", index=False, float_format="%.6f")
    (out / "summary.json").write_text(
        json.dumps({"sources": sources, "targets_pct": TARGETS}, indent=2) + "\n",
        encoding="utf-8",
    )
    return metrics.loc[
        metrics["mode"] == "combined",
        ["origin_idx", "area", "minutes", "residents", "share_pct", "new_residents"],
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--grid", type=Path, nargs="+", required=True)
    args = parser.parse_args()
    parent = Path("data/reports/accessibility/population")
    parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=parent) as tmp:
        out = Path(tmp) / "result"
        metrics = build(args.grid, out)
        saved = out.rename(parent / datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ"))
    print(metrics.round(3).to_string(index=False))
    print("Saved", saved)


if __name__ == "__main__":
    main()
