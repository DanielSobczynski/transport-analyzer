"""Scheduled first boarding within a combined walking and waiting budget."""

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

import geopandas as gpd
import pandas as pd

from transport_analyzer.accessibility.coverage import BUDGETS, GROUPS, classify
from transport_analyzer.routing.lesson import clock
from transport_analyzer.routing.trips import FIELDS, POLICIES, load_window


def analyse(points, links, rows, start, end, policy="driver"):
    """Count distinct reachable trip instances from each demand point."""
    horizon = max(BUDGETS) * 60
    if end <= start + horizon:
        raise ValueError("Exclusive GTFS window end must be later than the last threshold")
    p = points.set_index("point_idx").copy()
    if not p.index.is_unique or p.index.hasnans:
        raise ValueError("Invalid point identifiers")
    a = links.loc[links.point_idx.isin(p.index), ["point_idx", "physical_key", "walk_s"]]
    if (
        a.isna().any().any()
        or (a.walk_s < 0).any()
        or a.duplicated(["point_idx", "physical_key"]).any()
    ):
        raise ValueError("Invalid baseline links")
    best = a.groupby("point_idx").walk_s.min().reindex(p.index).astype("Int64")
    if not best.equals(p.access_best_s.astype("Int64")):
        raise ValueError("Links disagree with the walking baseline")
    legs = pd.DataFrame.from_records(rows, columns=FIELDS)
    eligible = legs.loc[
        legs.pickup.isin(POLICIES[policy]) & legs.dep_s.between(start, start + horizon),
        ["from_stop", "dep_s", "instance_index"],
    ]
    hits = a.merge(eligible, left_on="physical_key", right_on="from_stop", how="inner")
    hits["board_s"] = hits.dep_s - start
    hits = hits.loc[hits.walk_s <= hits.board_s].sort_values(
        ["board_s", "walk_s", "physical_key", "instance_index"]
    )
    first = hits.drop_duplicates("point_idx").set_index("point_idx")
    for col in ["board_s", "walk_s", "physical_key", "instance_index"]:
        p[col] = first[col].reindex(p.index).astype("Int64")
    p["wait_s"] = p.board_s - p.walk_s
    for m in BUDGETS:
        trips = hits.loc[hits.board_s <= 60 * m].groupby("point_idx").instance_index.nunique()
        p[f"trips_{m}"] = trips.reindex(p.index, fill_value=0).astype("int32")
        status = p[f"status_{m}"].replace({"covered": "no_departure"})
        p[f"boarding_{m}"] = status.mask(p[f"trips_{m}"] > 0, "boardable")
    return p.reset_index()


def summarize(p):
    rows = []
    for group in GROUPS:
        part = p if group == "study_area" else p.loc[p["area"] == group]
        pop = part.population
        total = int(pop.sum())
        for m in BUDGETS:
            counts = part[f"trips_{m}"]
            ok = counts > 0
            board = int(pop[ok].sum())
            walk = int(pop[part[f"status_{m}"] == "covered"].sum())
            if (ok & (part[f"status_{m}"] != "covered")).any():
                raise ValueError("Boarding exceeds physical reach")
            rows.append(
                {
                    "area": group,
                    "minutes": m,
                    "residents": total,
                    "walk_covered": walk,
                    "boardable": board,
                    "no_departure": walk - board,
                    "boardable_pct": round(100 * board / total, 4) if total else None,
                    "two_plus_trips": int(pop[counts >= 2].sum()),
                    "mean_wait_min": round(
                        float((part.wait_s[ok] * pop[ok]).sum()) / board / 60, 3
                    )
                    if board
                    else None,
                    "mean_board_min": round(
                        float((part.board_s[ok] * pop[ok]).sum()) / board / 60, 3
                    )
                    if board
                    else None,
                }
            )
    return pd.DataFrame(rows)


def build(access, window, root, policy="driver"):
    snapshot, version, names, meta, rows, _ = load_window(window)
    am = json.loads((access / "summary.json").read_text(encoding="utf-8"))
    if (am["snapshot"], am["gtfs_build"]) != (snapshot, version):
        raise ValueError("GTFS snapshot or build mismatch")
    if meta.get("no_active_trips_check_coverage"):
        raise ValueError("Check GTFS calendar coverage before interpreting this window")
    p = classify(gpd.read_parquet(access / "demand.parquet"), am)
    links = pd.read_parquet(
        access / "access.parquet", columns=["point_idx", "physical_key", "walk_s"]
    )
    if len(links) != am["access"]["links"] or not links.physical_key.isin(names).all():
        raise ValueError("Unexpected access links or stop keys")
    result = analyse(p, links, rows, meta["start_s"], meta["end_s"], policy)
    table = summarize(result)
    info = {
        "snapshot": snapshot,
        "gtfs_build": version,
        "access_build": access.name,
        "window": window.name,
        "date": meta["service_date"],
        "start": clock(meta["start_s"]),
        "policy": policy,
        "walking_speed_kmh": am["walking_speed_kmh"],
        "attribution": am["attribution"],
        "source": "ZTP Kraków, GUS NSP 2021",
        "budgets_min": BUDGETS,
    }
    root.mkdir(exist_ok=True, parents=True)
    dest = root / datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    with TemporaryDirectory(dir=root) as tmp:
        out = Path(tmp) / "result"
        out.mkdir()
        table.to_csv(out / "boarding.csv", index=False)
        result.to_file(
            out / "boarding.gpkg", layer="demand", driver="GPKG", index=False, engine="pyogrio"
        )
        (out / "summary.json").write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
        out.rename(dest)
    return dest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--window", required=True, type=Path)
    parser.add_argument("--access", required=True, type=Path)
    parser.add_argument("--out", type=Path, default=Path("data/reports/boarding"))
    parser.add_argument("--policy", choices=POLICIES, default="driver")
    args = parser.parse_args()
    dest = build(args.access, args.window, args.out, args.policy)
    print((dest / "boarding.csv").read_text(encoding="utf-8"))
    print("Saved", dest)


if __name__ == "__main__":
    main()
