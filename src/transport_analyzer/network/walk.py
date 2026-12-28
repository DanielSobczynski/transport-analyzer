"""Extract a directed, unsimplified walking graph from a local OSM snapshot."""

import argparse
import hashlib
import json
import math
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import geopandas as gpd
import numpy as np
import osmium
import pyarrow as pa
import pyarrow.parquet as pq
import shapely
from pyproj import CRS, Transformer

from transport_analyzer.settings import load_settings

LOCAL = {
    "footway",
    "pedestrian",
    "path",
    "steps",
    "living_street",
    "residential",
    "service",
    "track",
    "unclassified",
    "tertiary",
    "tertiary_link",
}
MAJOR = {"primary", "primary_link", "secondary", "secondary_link"}
ALLOW = {"yes", "designated", "permissive", "official"}
BLOCK = {"wall", "fence", "hedge", "retaining_wall", "city_wall", "wire_fence"}
SIDE = ("sidewalk", "sidewalk:left", "sidewalk:right", "sidewalk:both")


def permitted(tags):
    foot = tags.get("foot")
    if foot:
        return foot in ALLOW
    return tags.get("access", "yes") in ALLOW


def directions(tags):
    """Return signs relative to the OSM way order."""
    road = tags.get("highway")
    explicit = tags.get("foot") in ALLOW
    if not permitted(tags) or tags.get("area") == "yes" or tags.get("motorroad") == "yes":
        return ()
    if road not in LOCAL | MAJOR and not (road in {"cycleway", "bridleway"} and explicit):
        return ()
    sides = {tags.get(k) for k in SIDE}
    attached = bool(sides & {"yes", "both", "left", "right"})
    if "separate" in sides and not attached:
        return ()
    if road in MAJOR and not (explicit or attached):
        return ()
    one = tags.get("oneway:foot", "no")
    return tuple(
        sign
        for sign, key in [(1, "forward"), (-1, "backward")]
        if tags.get(f"foot:{key}", "yes") in ALLOW
        and not (sign == 1 and one == "-1")
        and not (sign == -1 and one in ("yes", "1", "true"))
    )


def blocked(tags):
    return not permitted(tags) or (
        tags.get("barrier") in BLOCK and tags.get("foot") not in ALLOW
    )


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def edge_schema():
    geo = {
        "version": "1.0.0",
        "primary_column": "geometry",
        "columns": {
            "geometry": {
                "encoding": "WKB",
                "geometry_types": ["LineString"],
                "crs": CRS.from_epsg(2180).to_json_dict(),
            }
        },
    }
    return pa.schema(
        [
            ("way_id", pa.int64()),
            ("segment", pa.int32()),
            ("direction", pa.int8()),
            ("u", pa.int64()),
            ("v", pa.int64()),
            ("length_m", pa.float64()),
            ("walk_s", pa.float64()),
            *[
                (k, pa.string())
                for k in (
                    "highway",
                    "footway",
                    "bridge",
                    "tunnel",
                    "layer",
                    "surface",
                    "sidewalk",
                    "foot",
                    "access",
                )
            ],
            ("geometry", pa.binary()),
        ],
        metadata={b"geo": json.dumps(geo).encode()},
    )


class Graph:
    def __init__(self, region, speed, writer):
        self.region = region
        shapely.prepare(region)
        self.bounds = gpd.GeoSeries([region], crs=2180).to_crs(4326).total_bounds
        self.transform = Transformer.from_crs(4326, 2180, always_xy=True)
        self.speed = speed
        self.writer = writer
        self.points = {}
        self.special = {}
        self.pending = []
        self.stats = Counter()
        self.classes = Counter()
        self.length = 0.0

    def consume(self, item):
        if item.is_node():
            if item.location.valid():
                west, south, east, north = self.bounds
                if west <= item.lon <= east and south <= item.lat <= north:
                    tags = dict(item.tags)
                    if (
                        blocked(tags)
                        or tags.get("barrier")
                        or tags.get("highway") == "crossing"
                        or tags.get("crossing")
                    ):
                        self.special[item.id] = tags
            return
        if not item.is_way():
            return
        tags = dict(item.tags)
        signs = directions(tags)
        if not signs:
            return
        west, south, east, north = self.bounds
        prev = None
        for i, node in enumerate(item.nodes):
            if not node.location.valid():
                self.stats["missing_references"] += 1
                prev = None
                continue
            lon, lat = node.lon, node.lat
            if not (west <= lon <= east and south <= lat <= north) or blocked(
                self.special.get(node.ref, {})
            ):
                prev = None
                continue
            current = (node.ref, lon, lat)
            if prev is not None:
                self.pending.append((item.id, i - 1, prev, current, signs, tags))
            prev = current
        if len(self.pending) >= 25000:
            self.flush()

    def flush(self):
        if not self.pending:
            return
        coords = np.array(
            [(a[1], a[2], b[1], b[2]) for _, _, a, b, _, _ in self.pending]
        ).reshape(-1, 2)
        x, y = self.transform.transform(coords[:, 0], coords[:, 1])
        xy = np.column_stack([x, y]).reshape(-1, 2, 2)
        inside = shapely.covers(self.region, shapely.linestrings(xy))
        rows = []
        for idx in np.flatnonzero(inside):
            way, segment, a, b, signs, tags = self.pending[idx]
            p, q = xy[idx]
            distance = math.dist(p, q)
            if a[0] == b[0] or distance <= 0 or not math.isfinite(distance):
                self.stats["degenerate_segments"] += 1
                continue
            self.points[a[0]] = tuple(p)
            self.points[b[0]] = tuple(q)
            self.length += distance
            self.stats["segments"] += 1
            for sign in signs:
                u, v = (a[0], b[0]) if sign == 1 else (b[0], a[0])
                self.classes[tags["highway"]] += 1
                rows.append(
                    (
                        way,
                        segment,
                        sign,
                        u,
                        v,
                        distance,
                        distance * 3.6 / self.speed,
                        *(
                            tags.get(k)
                            for k in (
                                "highway",
                                "footway",
                                "bridge",
                                "tunnel",
                                "layer",
                                "surface",
                                "sidewalk",
                                "foot",
                                "access",
                            )
                        ),
                    )
                )
        if rows:
            cols = list(zip(*rows, strict=True))
            geom = shapely.linestrings(
                [
                    [self.points[u], self.points[v]]
                    for u, v in zip(cols[3], cols[4], strict=True)
                ]
            )
            self.writer.write_table(
                pa.Table.from_arrays([*cols, shapely.to_wkb(geom)], schema=edge_schema())
            )
        self.pending.clear()


def extract(pbf, boundary, out, speed, buffer_m):
    tic = perf_counter()
    if not math.isfinite(buffer_m) or buffer_m < 0 or speed <= 0:
        raise ValueError("Invalid buffer or walking speed")
    area = gpd.read_file(boundary).to_crs(2180).geometry.union_all()
    if area.is_empty or not area.is_valid:
        raise ValueError("Invalid analytical extent")
    region = area.buffer(buffer_m)
    out.mkdir()
    reader = osmium.FileProcessor(str(pbf), osmium.osm.NODE | osmium.osm.WAY)
    stamp = reader.header.get("osmosis_replication_timestamp")
    stream = reader.with_locations("sparse_mem_array").with_filter(
        osmium.filter.KeyFilter("highway", "barrier", "foot", "access", "crossing")
    )
    with pq.ParquetWriter(out / "edges.parquet", edge_schema(), compression="zstd") as writer:
        graph = Graph(region, speed, writer)
        print("Indexing PBF nodes and reading ways...", flush=True)
        for count, obj in enumerate(stream, 1):
            graph.consume(obj)
            if count % 100000 == 0:
                print(
                    f"{count:,} tagged objects processed | {len(graph.points):,} graph nodes",
                    flush=True,
                )
        graph.flush()
    if not graph.points:
        raise ValueError("No edges found. Check the regional PBF and boundary.")
    ids = list(graph.points)
    xy = np.array(list(graph.points.values()))
    tags = [graph.special.get(k, {}) for k in ids]
    nodes = gpd.GeoDataFrame(
        {
            "node_id": ids,
            "x": xy[:, 0],
            "y": xy[:, 1],
            "barrier": [t.get("barrier", "") for t in tags],
            "crossing": [
                t.get("crossing") or ("yes" if t.get("highway") == "crossing" else "")
                for t in tags
            ],
        },
        geometry=shapely.points(xy),
        crs=2180,
    )
    nodes.to_parquet(out / "nodes.parquet", index=False, compression="zstd")
    edges = pq.ParquetFile(out / "edges.parquet").metadata.num_rows
    if edges != sum(graph.classes.values()):
        raise ValueError("Edge count mismatch")
    report = {
        "input": pbf.name,
        "pbf_sha256": digest(pbf),
        "boundary_sha256": digest(boundary),
        "replication_timestamp": stamp or None,
        "buffer_m": buffer_m,
        "walking_speed_kmh": speed,
        "nodes": len(ids),
        "directed_edges": edges,
        "segment_km": round(graph.length / 1000, 3),
        "segments": graph.stats["segments"],
        "missing_references_in_source": graph.stats["missing_references"],
        "degenerate_segments": graph.stats["degenerate_segments"],
        "edges_by_highway": dict(graph.classes),
        "seconds": round(perf_counter() - tic, 2),
        "attribution": "© OpenStreetMap contributors, ODbL 1.0",
    }
    (out / "summary.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pbf", type=Path, required=True)
    parser.add_argument("--buffer-m", type=float, default=1200)
    args = parser.parse_args()
    area, routing = load_settings(Path.cwd())
    boundary = Path(area.analysis_boundary)
    if not boundary.is_file():
        parser.error(
            "Run python -m transport_analyzer.spatial.georoute without --check-only first"
        )
    if not args.pbf.is_file():
        parser.error("Missing local PBF")
    parent = Path("data/processed/walk")
    parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=parent) as tmp:
        out = Path(tmp) / "graph"
        report = extract(args.pbf, boundary, out, routing.walking_speed_kmh, args.buffer_m)
        print(json.dumps(report, indent=2))
        print("Saved", out.rename(parent / datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")))


if __name__ == "__main__":
    main()
