"""Run a balanced one-hour accessibility experiment and export a local web preview."""

import argparse
import json
import shutil
import tomllib
from datetime import UTC, datetime
from itertools import combinations
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import duckdb
import geopandas as gpd
import numpy as np
import pandas as pd

from transport_analyzer.accessibility import export
from transport_analyzer.network.transfers import read
from transport_analyzer.routing.lesson import clock
from transport_analyzer.routing.multimodal import (
    load_data,
    origin_point,
    transit_times,
    walking_times,
)
from transport_analyzer.settings import load_settings
from transport_analyzer.temporal.schedule import plan, service_counts, windows


def origins(data, stops, codes):
    selected = {}
    for code in codes:
        idx, offset = origin_point(data.frames["demand"], stops, code)
        if idx in selected or pd.isna(data.points.loc[idx].node_idx) or offset > 250:
            raise ValueError(f"Check duplicated, unsnapped or distant origin for {code}")
        name = stops.loc[stops.stop_code == code, "stop_name"].iloc[0]
        xy = data.points.loc[[idx]].to_crs(4326).geometry.iloc[0]
        selected[idx] = {
            "code": code,
            "name": str(name),
            "offset_m": offset,
            "coordinates": [round(xy.x, 6), round(xy.y, 6)],
        }
    return selected


def metrics(frames, walk, transit):
    cells, poi = frames["demand"], frames["poi"]
    ids = cells.point_idx.to_numpy()
    pids = poi.point_idx.to_numpy()
    pop = cells.population.to_numpy(dtype=np.int64)
    city = cells.in_city.to_numpy(dtype=bool)
    urban = poi.in_city.to_numpy(dtype=bool)
    rows = []
    for mode, t in zip(export.MODES, (walk, transit, np.minimum(walk, transit)), strict=True):
        for m in export.LIMITS:
            c = t[ids] <= m * 60
            p = t[pids] <= m * 60
            rows.append(
                {
                    "mode": mode,
                    "minutes": m,
                    "cells": int(c.sum()),
                    "residents": int(pop[c].sum()),
                    "city_residents": int(pop[c & city].sum()),
                    "poi": int(p.sum()),
                    "city_poi": int((p & urban).sum()),
                }
            )
    return rows


def compare(rows, baseline):
    df = pd.DataFrame(rows)
    key = ["origin_idx", "start", "minutes"]
    base = df.loc[df.day == baseline, [*key, "residents", "poi"]].rename(
        columns={"residents": "base_residents", "poi": "base_poi"}
    )
    df = df.merge(base, on=key, validate="many_to_one", how="left")
    if df.base_residents.isna().any():
        raise ValueError("Unmatched baseline")
    for field in ("residents", "poi"):
        ref = df[f"base_{field}"]
        df[f"delta_{field}"] = df[field] - ref
        df[f"change_{field}_pct"] = 100 * df[f"delta_{field}"] / ref.where(ref > 0)
    variation = (
        df.groupby(["origin_idx", "name", "day", "minutes"], sort=False)
        .agg(
            samples=("start", "size"),
            mean_residents=("residents", "mean"),
            min_residents=("residents", "min"),
            max_residents=("residents", "max"),
            sd_residents=("residents", "std"),
            mean_poi=("poi", "mean"),
            min_poi=("poi", "min"),
            max_poi=("poi", "max"),
        )
        .reset_index()
    )
    variation["cv_pct"] = (
        100
        * variation.sd_residents
        / variation.mean_residents.where(variation.mean_residents > 0)
    )
    return df, variation


def day_matches(scenarios):
    profiles = {}
    for item in scenarios:
        key = (item["origin_idx"], item["start"])
        profiles.setdefault(item["day"], {})[key] = item["times"]["sha256"]
    return [[a, b] for a, b in combinations(profiles, 2) if profiles[a] == profiles[b]]


def run(db, grid, config, out, area, routing):
    tic = perf_counter()
    days, starts, codes, baseline = plan(config)
    counts = service_counts(db, days)
    if not counts.all_active.all() or routing.max_journey_min < 60:
        raise ValueError("Review calendar coverage and journey horizon")
    root = Path("data/processed")
    meta = read(grid)
    info = read(Path(meta["scenario"]))
    if any(
        meta[k] != info[k]
        for k in ("snapshot", "access_build", "date", "start", "deadline", "origin_idx")
    ):
        raise ValueError("Source scenario mismatch")
    version = info["gtfs_build"]
    window = Path("data/reports") / info["snapshot"] / "connections" / version / info["window"]
    data = load_data(root, window, root / "access" / info["access_build"], routing)
    if data.manifest["gtfs_build"] != version or info["minimum_s"] != routing.min_transfer_s:
        raise ValueError("GTFS build or transfer policy changed")
    stops = gpd.read_parquet(
        root / "transfers" / data.manifest["transfer_build"] / "transfer_stops.parquet"
    )
    places = origins(data, stops, codes)
    web = out / "web"
    dest = web / "data"
    catalog = export.build([grid], Path(area.city_boundary), dest)
    for name in (
        "preview.html",
        "preview.mjs",
        "data-reader.mjs",
        "verify.mjs",
        "temporal.html",
    ):
        shutil.copyfile(Path("web") / name, web / name)
    reference = catalog["scenarios"].pop()
    catalog["baseline"] = baseline
    expected = np.frombuffer(
        (dest / reference["times"]["file"]).read_bytes(), dtype="<u2"
    ).reshape(-1, 2)
    if len(expected) != len(data.points):
        raise ValueError("Spatial build size mismatch")
    for key, ident in (("cells", "grid_id"), ("poi", "poi_id")):
        original = data.frames["demand" if key == "cells" else "poi"].sort_values("point_idx")
        layer = (
            gpd.read_parquet(grid / "cells.parquet")
            if key == "cells"
            else gpd.read_file(grid / "accessibility.gpkg", layer="poi")
        )
        layer = layer.sort_values("point_idx")
        for field in (
            ident,
            "point_idx",
            "in_city",
            "population" if key == "cells" else "category",
        ):
            if not np.array_equal(original[field].to_numpy(), layer[field].to_numpy()):
                raise ValueError("Spatial identifiers or attributes changed")
    walks = {idx: walking_times(data.points, idx, data.graph, 3600) for idx in places}
    rows = []
    performance = []
    verified = False
    for label, day, start, frame in windows(db, days, starts):
        legs = list(frame.drop(columns="feed").itertuples(index=False, name=None))
        print(label, clock(start), len(legs), "legs", flush=True)
        for idx, place in places.items():
            begin = perf_counter()
            walk = walks[idx]
            transit, initial, _, trips = transit_times(
                idx,
                data.access,
                data.egress,
                legs,
                data.paths,
                start,
                start + 3600,
                routing.min_transfer_s,
                info["policy"],
            )
            scan_ms = (perf_counter() - begin) * 1000
            stats = metrics(data.frames, walk, transit)
            times = np.column_stack([walk, transit])
            encoded = np.where(np.isfinite(times), times, export.NULL).astype("<u2")
            if (idx, str(day), clock(start)) == (
                info["origin_idx"],
                info["date"],
                info["start"],
            ):
                if not np.array_equal(
                    encoded, np.where(expected <= 3600, expected, export.NULL)
                ):
                    raise ValueError("60-minute reference travel times differ")
                verified = True
            sid = f"{day}_{start}_{idx}"
            catalog["scenarios"].append(
                {
                    "id": sid,
                    "date": str(day),
                    "day": label,
                    "start": clock(start),
                    "deadline": clock(start + 3600),
                    "origin_idx": idx,
                    **place,
                    "metrics": stats,
                    "times": export.asset(dest, "times", "bin", encoded.tobytes()),
                }
            )
            keys = {
                "id": sid,
                "origin_idx": idx,
                "name": place["name"],
                "day": label,
                "date": str(day),
                "start": clock(start),
            }
            performance.append(
                {
                    **keys,
                    "legs": len(legs),
                    "initial_stops": len(initial),
                    "reachable_instances": trips,
                    "transit_ms": scan_ms,
                }
            )
            for stat in stats:
                if stat["mode"] == "combined":
                    rows.append({**keys, **stat})
    df, variation = compare(rows, baseline)
    report = {
        "baseline": baseline,
        "scenarios": len(performance),
        "identical_sampled_days": day_matches(catalog["scenarios"]),
        "origins": places,
        "horizon_min": 60,
        "reference_checked": verified,
        "reference_points": len(expected) if verified else 0,
        "snapshot": meta["snapshot"],
        "gtfs_build": version,
        "access_build": meta["access_build"],
        "policy": info["policy"],
        "minimum_s": routing.min_transfer_s,
        "seconds": round(perf_counter() - tic, 3),
    }
    for name, table in (
        ("calendar", counts),
        ("comparison", df),
        ("variation", variation),
        ("performance", pd.DataFrame(performance)),
    ):
        table.to_csv(
            out / f"{name}.csv", index=False, float_format="%.4f", encoding="utf-8-sig"
        )
    (dest / "manifest.json").write_bytes(export.encode(catalog))
    (out / "summary.json").write_bytes(export.encode(report))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--grid", required=True, type=Path)
    parser.add_argument("--config", type=Path, default=Path("config/temporal.toml"))
    parser.add_argument("--calendar-only", action="store_true")
    args = parser.parse_args()
    cfg = tomllib.loads(args.config.read_text(encoding="utf-8"))
    area, routing = load_settings(Path.cwd())
    meta = read(args.grid)
    root = Path("data/processed")
    version = read(root / "access" / meta["access_build"])["gtfs_build"]
    path = root / meta["snapshot"] / version / "transport.duckdb"
    with duckdb.connect(str(path), read_only=True) as db:
        db.execute("SET threads=4")
        if args.calendar_only:
            print(service_counts(db, plan(cfg)[0]).to_string(index=False))
            return
        parent = Path("data/reports/temporal")
        parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=parent) as tmp:
            out = Path(tmp) / "result"
            report = run(db, args.grid, cfg, out, area, routing)
            saved = out.rename(parent / datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ"))
        print(json.dumps(report, indent=2, ensure_ascii=False))
        print("Saved", saved)


if __name__ == "__main__":
    main()
