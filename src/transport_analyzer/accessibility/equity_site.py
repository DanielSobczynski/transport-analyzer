"""Add optional equity assets to a separate copy of the compact Pages build."""

import argparse
import gzip
import hashlib
import json
import shutil
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

import geopandas as gpd

from transport_analyzer.accessibility.clusters import BUDGETS, KINDS
from transport_analyzer.accessibility.equity import measure
from transport_analyzer.accessibility.pages import STATIC
from transport_analyzer.accessibility.screening import BANDS


def read(path):
    return json.loads(path.read_bytes())


def pack(p, audit, meta, features):
    p = p.sort_values("point_idx").reset_index(drop=True)
    if (
        p.crs.to_epsg() != 2180
        or audit.crs != p.crs
        or len(p) != len(features)
        or p.point_idx.tolist() != list(range(len(p)))
        or not audit.cluster_id.is_unique
    ):
        raise ValueError("Invalid grid or cluster identifiers")
    for i, f in enumerate(features):
        props = f["properties"]
        if (
            f["id"] != i
            or props["population"] != p.population.iat[i]
            or bool(props["in_city"]) != bool(p.in_city.iat[i])
        ):
            raise ValueError("Web grid mismatch")
    n = meta["scenarios"]
    result = {"n": n, "days": meta["days"], "starts": meta["starts"], "bands": list(BANDS)}
    centers = p.geometry.centroid
    for m in BUDGETS:
        metrics = {}
        for area in ("study_area", "city", "outside_city"):
            q = p if area == "study_area" else p[p["area"] == area]
            metrics[area] = measure(q, m, n)[0]
        rows = []
        for kind, bands in KINDS.items():
            subset = audit[(audit.minutes == m) & (audit.kind == kind)].sort_values("rank_pop")
            mask = p[f"class_{m}"].isin(bands) & p.population.gt(0)
            q = gpd.GeoDataFrame(
                p.loc[mask, ["point_idx", "population"]], geometry=centers[mask]
            )
            matches = q.sjoin(
                subset[["cluster_id", "geometry"]], how="left", predicate="within"
            )
            if len(matches) != len(q) or matches.cluster_id.isna().any():
                raise ValueError("Ambiguous cluster membership")
            grouped = matches.groupby("cluster_id")
            sums = grouped.population.sum().to_dict()
            indices = grouped.point_idx.agg(list).to_dict()
            for row in subset.itertuples():
                if (
                    sums.get(row.cluster_id) != row.residents
                    or len(indices[row.cluster_id]) != row.cells
                ):
                    raise ValueError("Cluster totals disagree")
                rows.append(
                    {
                        "id": row.cluster_id,
                        "kind": kind,
                        "rank": int(row.rank_pop),
                        "residents": int(row.residents),
                        "edge": round(row.edge_pct, 4),
                        "strict": round(row.strict_pct, 4) if kind == "schedule" else None,
                        "mean": round(row.mean_pct, 4) if kind == "schedule" else None,
                        "queen": int(row.queen_residents),
                        "ids": indices[row.cluster_id],
                    }
                )
        result[m] = {
            "metrics": metrics,
            "clusters": rows,
            "classes": [list(BANDS).index(x) for x in p[f"class_{m}"]],
            "hits": p[f"hits_{m}"].astype(int).tolist(),
        }
    return result


def build(pages, source, root):
    meta = read(source / "summary.json")
    screening = source.parent.parent / "screening" / meta["screening_build"]
    catalog = read(pages / "data/manifest.json")
    if any(catalog[k] != meta[k] for k in ("snapshot", "access_build", "policy")):
        raise ValueError("Incompatible Pages and equity inputs")
    dates = {(d, t) for d in meta["days"].values() for t in meta["starts"]}
    if (
        dates != {(s["date"], s["start"]) for s in catalog["scenarios"]}
        or len(dates) != meta["scenarios"]
    ):
        raise ValueError("Incompatible departure sample")
    entry = catalog["layers"]["cells"]
    raw = gzip.decompress((pages / "data" / entry["file"]).read_bytes())
    if hashlib.sha256(raw).hexdigest() != entry["sha256"]:
        raise ValueError("Invalid cells checksum")
    data = pack(
        gpd.read_file(screening / "screening.gpkg", layer="cells"),
        gpd.read_file(source / "audit.gpkg", layer="audit"),
        meta,
        json.loads(raw)["features"],
    )
    raw = json.dumps(data, allow_nan=False, separators=(",", ":")).encode()
    packed = gzip.compress(raw, mtime=0)
    name = hashlib.sha256(packed).hexdigest() + ".bin"
    catalog["equity"] = {
        "file": name,
        "encoding": "gzip",
        "packed_bytes": len(packed),
        "bytes": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "audit": source.name,
    }
    root.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=root) as tmp:
        out = Path(tmp) / "result"
        (out / "data").mkdir(parents=True)
        for f in STATIC:
            path = out / f
            path.parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(pages / f, path)
        for item in [*catalog["layers"].values(), *(s["times"] for s in catalog["scenarios"])]:
            f = item["file"]
            if Path(f).name != f or not f.endswith(".bin"):
                raise ValueError("Expected compact Pages assets")
            shutil.copyfile(pages / "data" / f, out / "data" / f)
        for f in ["app.mjs", "equity.mjs", "equity.css"]:
            shutil.copyfile(Path("web/app") / f, out / f)
        if 'import("./equity.mjs")' not in (out / "app.mjs").read_text(encoding="utf-8"):
            raise ValueError("Apply equity-7.8.patch first")
        (out / "data" / name).write_bytes(packed)
        (out / "data/manifest.json").write_text(
            json.dumps(catalog, separators=(",", ":")), encoding="utf-8"
        )
        print("Equity gzip bytes", len(packed))
        return out.rename(root / datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pages", type=Path, default=Path("pages"))
    parser.add_argument("--robustness", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=Path("data/reports/equity_site"))
    args = parser.parse_args()
    print("Saved", build(args.pages, args.robustness, args.out))


if __name__ == "__main__":
    main()
