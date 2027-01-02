"""Matched first-boarding comparisons across dates and departure times."""

import argparse
import json
import tomllib
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb
import geopandas as gpd
import pandas as pd

from transport_analyzer.accessibility.boarding import analyse, summarize
from transport_analyzer.accessibility.coverage import BUDGETS, classify
from transport_analyzer.routing.lesson import clock
from transport_analyzer.routing.trips import FIELDS
from transport_analyzer.temporal.schedule import plan, windows


def read(folder):
    return json.loads((folder / "summary.json").read_text(encoding="utf-8"))


def compare(table, baseline):
    keys = ["area", "minutes", "start"]
    base = table.loc[table.day == baseline, keys + ["boardable"]].rename(
        columns={"boardable": "base"}
    )
    t = table.merge(base, on=keys, how="left", validate="many_to_one")
    if t.base.isna().any():
        raise ValueError("Incomplete baseline")
    t["delta_residents"] = t.boardable - t.base
    t["delta_pp"] = (100 * t.delta_residents / t.residents.where(t.residents > 0)).round(4)
    t["among_walk_pct"] = (100 * t.boardable / t.walk_covered.where(t.walk_covered > 0)).round(
        4
    )
    return t


def check(table, reference, info):
    matched = table.loc[(table.date == info["date"]) & (table.start == info["start"])]

    def ordered(t):
        return t.sort_values(["area", "minutes"]).reset_index(drop=True)

    pd.testing.assert_frame_equal(
        ordered(matched[reference.columns]),
        ordered(reference),
        check_dtype=False,
        check_exact=False,
        rtol=0,
        atol=1e-8,
    )


def spatial(points, hits, total):
    p = points.copy()
    for m in BUDGETS:
        count = hits[m].reindex(p.point_idx).to_numpy()
        if not ((count >= 0) & (count <= total)).all():
            raise ValueError("Invalid sample count")
        p[f"hits_{m}"] = count
        flag = p[f"status_{m}"].copy()
        walk = flag.eq("covered")
        flag.loc[walk] = "some"
        flag.loc[walk & (count == 0)] = "none"
        flag.loc[walk & (count == total)] = "all"
        p[f"sample_{m}"] = flag
    return p


def build(access, reference, config, root):
    am = read(access)
    ref = read(reference)
    if ref["access_build"] != access.name or any(
        ref[k] != am[k] for k in ("snapshot", "gtfs_build", "walking_speed_kmh")
    ):
        raise ValueError("Incompatible access and boarding builds")
    days, starts, _, baseline = plan(tomllib.loads(config.read_text(encoding="utf-8")))
    points = classify(gpd.read_parquet(access / "demand.parquet"), am)
    links = pd.read_parquet(
        access / "access.parquet", columns=["point_idx", "physical_key", "walk_s"]
    )
    src = Path("data/processed") / am["snapshot"] / am["gtfs_build"]
    keys = pd.read_parquet(src / "physical_stops.parquet", columns=["physical_key"])
    if (
        len(links) != am["access"]["links"]
        or not links.physical_key.isin(keys.physical_key).all()
    ):
        raise ValueError("Invalid access links")
    hits = {m: pd.Series(0, index=points.point_idx, dtype="int32") for m in BUDGETS}
    tables = []
    with duckdb.connect(str(src / "transport.duckdb"), read_only=True) as db:
        db.execute("SET threads=4")
        for label, day, start, frame in windows(db, days, starts):
            print(label, day, clock(start), flush=True)
            rows = list(frame[list(FIELDS)].itertuples(index=False, name=None))
            result = analyse(points, links, rows, start, start + 3600, ref["policy"])
            for m in BUDGETS:
                hits[m] += result.set_index("point_idx")[f"trips_{m}"].gt(0).astype("int32")
            tables.append(
                summarize(result).assign(day=label, date=str(day), start=clock(start))
            )
    if len(tables) != len(days) * len(starts):
        raise ValueError("Incomplete scenario set")
    table = pd.concat(tables, ignore_index=True)
    check(table, pd.read_csv(reference / "boarding.csv"), ref)
    table = compare(table, baseline)
    p = spatial(points, hits, len(tables))
    stats = []
    for m in BUDGETS:
        counts = p.groupby(["area", f"sample_{m}"]).population.sum().reset_index()
        stats.append(counts.rename(columns={f"sample_{m}": "status"}).assign(minutes=m))
    info = {
        k: ref[k]
        for k in (
            "snapshot",
            "gtfs_build",
            "access_build",
            "policy",
            "walking_speed_kmh",
            "attribution",
            "source",
        )
    }
    info.update(
        reference=reference.name,
        verified_rows=9,
        scenarios=len(tables),
        baseline=baseline,
        days={k: str(v) for k, v in days.items()},
        starts=[clock(s) for s in starts],
    )
    root.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=root) as tmp:
        out = Path(tmp) / "result"
        out.mkdir()
        table.to_csv(out / "comparison.csv", index=False)
        pd.concat(stats).to_csv(out / "persistence.csv", index=False)
        p.to_file(
            out / "persistence.gpkg",
            layer="demand",
            driver="GPKG",
            index=False,
            engine="pyogrio",
        )
        (out / "summary.json").write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
        return out.rename(root / datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--access", required=True, type=Path)
    parser.add_argument("--reference", required=True, type=Path)
    parser.add_argument("--config", type=Path, default=Path("config/temporal.toml"))
    parser.add_argument("--out", type=Path, default=Path("data/reports/boarding_temporal"))
    args = parser.parse_args()
    saved = build(args.access, args.reference, args.config, args.out)
    print("Reference matched. Saved", saved)


if __name__ == "__main__":
    main()
