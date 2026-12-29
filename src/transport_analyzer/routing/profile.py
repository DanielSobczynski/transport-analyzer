"""Compare one-to-all accessibility at several departures within one GTFS window."""

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

import geopandas as gpd
import numpy as np
import pandas as pd
from shapely.geometry import Point

from transport_analyzer.gtfs.time import service_seconds
from transport_analyzer.network.transfers import read
from transport_analyzer.routing.lesson import clock
from transport_analyzer.routing.multimodal import build
from transport_analyzer.routing.trips import POLICIES
from transport_analyzer.settings import load_settings


def select_point(demand, xy):
    if not np.isfinite(xy).all() or demand.crs.to_epsg() != 2180:
        raise ValueError("Expected finite EPSG:2180 coordinates")
    cells = demand.loc[demand.population > 0]
    distance = cells.geometry.distance(Point(*xy))
    if cells.empty or distance.min() > 150:
        raise ValueError("No populated centroid within 150 m. Check EPSG:2180 or use --point.")
    return int(cells.loc[distance == distance.min()].point_idx.min()), round(
        float(distance.min()), 3
    )


def validate_times(meta, starts, horizon, maximum):
    if not 0 < horizon <= maximum or not starts or len(set(starts)) != len(starts):
        raise ValueError("Choose distinct departures and a valid horizon")
    if min(starts) < meta["start_s"] or max(starts) + 60 * horizon > meta["end_s"]:
        raise ValueError("Every departure needs the full horizon inside the GTFS window")


def categories(poi, minutes):
    counts = poi.groupby("category", observed=True).size().rename("total").to_frame()
    for field in ("walk_s", "transit_s", "best_s"):
        reached = poi[field].le(minutes * 60).fillna(False)
        counts[field[:-2]] = reached.groupby(poi.category, observed=True).sum().astype(int)
    counts["additional"] = counts.best - counts.walk
    return counts.reset_index()


def target_info(frame, target, start):
    row = frame.loc[frame.point_idx == target].iloc[0]
    result = {
        "target_idx": target,
        "category": str(row.get("category", "demand")),
        "mode": str(row.best_mode),
    }
    for field in ("walk_s", "transit_s", "best_s"):
        result[field] = None if pd.isna(row[field]) else int(row[field])
    result["arrival"] = None if result["best_s"] is None else clock(start + result["best_s"])
    return result


def compare(
    root,
    window,
    access,
    out,
    routing,
    starts,
    horizon,
    point=None,
    xy=None,
    target=None,
    policy="driver",
):
    validate_times(read(window), starts, horizon, routing.max_journey_min)
    thresholds = [m for m in routing.thresholds_min if m <= horizon]
    if not thresholds:
        raise ValueError("Horizon must include a configured threshold")
    offset = None
    if xy is not None:
        point, offset = select_point(gpd.read_parquet(access / "demand.parquet"), xy)
    if target is not None and not 0 <= target < read(access)["points"]:
        raise ValueError("Unknown target point_idx")
    out.mkdir()
    totals = []
    details = []
    targets = []
    for start in sorted(starts):
        label = clock(start)
        scenario = out / label.replace(":", "")
        report = build(
            root,
            window,
            access,
            scenario,
            routing,
            point=point,
            policy=policy,
            departure=start,
            horizon=horizon,
        )
        poi = pd.read_parquet(
            scenario / "poi.parquet",
            columns=["point_idx", "category", "walk_s", "transit_s", "best_s", "best_mode"],
        )
        if target is not None:
            frame = (
                poi
                if poi.point_idx.eq(target).any()
                else pd.read_parquet(scenario / "demand.parquet")
            )
            targets.append({"start": label, **target_info(frame, target, start)})
        for m in thresholds:
            combined = report["combined"][str(m)]
            walk = report["walk_only"][str(m)]
            table = categories(poi, m)
            if int(table.best.sum()) != combined["poi"]:
                raise ValueError("Category totals disagree with spatial output")
            details.append(table.assign(start=label, minutes=m))
            totals.append(
                {
                    "start": label,
                    "minutes": m,
                    **combined,
                    "extra_residents": combined["residents"] - walk["residents"],
                    "extra_poi": combined["poi"] - walk["poi"],
                }
            )
    pd.DataFrame(totals).to_csv(out / "comparison.csv", index=False)
    pd.concat(details, ignore_index=True).to_csv(
        out / "categories.csv", index=False, encoding="utf-8-sig"
    )
    if targets:
        pd.DataFrame(targets).to_csv(out / "target.csv", index=False, encoding="utf-8-sig")
    summary = {
        "created_utc": datetime.now(UTC).isoformat(),
        "window": window.name,
        "access_build": access.name,
        "date": report["date"],
        "origin_idx": point,
        "requested_xy": xy,
        "offset_m": offset,
        "horizon_min": horizon,
        "policy": policy,
        "targets": targets,
        "departures": [r for r in totals if r["minutes"] == thresholds[-1]],
    }
    (out / "summary.json").write_text(
        json.dumps(summary, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--window", required=True, type=Path)
    parser.add_argument("--access", required=True, type=Path)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--point", type=int)
    group.add_argument("--xy", type=float, nargs=2)
    parser.add_argument("--target", type=int)
    parser.add_argument("--starts", nargs="+", type=service_seconds, required=True)
    parser.add_argument("--minutes", type=int, default=60)
    parser.add_argument("--policy", choices=POLICIES, default="driver")
    args = parser.parse_args()
    parent = Path("data/reports/routing/profiles")
    parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=parent) as tmp:
        out = Path(tmp) / "profile"
        report = compare(
            Path("data/processed"),
            args.window,
            args.access,
            out,
            load_settings(Path.cwd())[1],
            args.starts,
            args.minutes,
            args.point,
            args.xy,
            args.target,
            args.policy,
        )
        saved = out.rename(parent / datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ"))
    print(json.dumps(report, indent=2, ensure_ascii=False))
    print("Saved", saved)


if __name__ == "__main__":
    main()
