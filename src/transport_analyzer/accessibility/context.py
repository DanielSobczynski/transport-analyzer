"""Extract display-only geographic context from a local OSM extract."""

import hashlib

import osmium
import shapely
from shapely.geometry import LineString, Polygon, box, mapping

from transport_analyzer.accessibility.export import asset, encode

PLACES = ("city", "town", "suburb", "quarter", "village", "neighbourhood")


class Context(osmium.SimpleHandler):
    def __init__(self, bounds):
        super().__init__()
        self.bounds = bounds
        self.features = []
        self.factory = osmium.geom.WKBFactory()

    def node(self, node):
        place = node.tags.get("place")
        name = node.tags.get("name")
        if place in PLACES and name and node.location.valid():
            point = shapely.Point(node.location.lon, node.location.lat)
            if self.bounds.covers(point):
                self.add(point, "place", name=name, rank=PLACES.index(place))

    def add(self, shape, kind, **props):
        self.features.append(
            {
                "type": "Feature",
                "properties": {"kind": kind, **props},
                "geometry": mapping(shape),
            }
        )

    def area(self, area):
        """Use libosmium rings for closed ways and assembled multipolygons."""
        tags = area.tags
        if (
            tags.get("natural") == "water"
            or tags.get("waterway") == "riverbank"
            or tags.get("landuse") in ("reservoir", "basin")
        ):
            kind = "water"
        elif (
            tags.get("natural") in ("wood", "grassland")
            or tags.get("leisure") in ("park", "garden")
            or tags.get("landuse") in ("forest", "meadow", "grass")
        ):
            kind = "green"
        else:
            return
        try:
            geom = shapely.from_wkb(self.factory.create_multipolygon(area))
        except (RuntimeError, shapely.errors.GEOSException):
            return
        for polygon in geom.geoms:
            if polygon.is_valid and polygon.intersects(self.bounds):
                clipped = polygon.intersection(self.bounds).simplify(
                    0.000018 if kind == "water" else 0.00005
                )
                for part in shapely.get_parts(clipped):
                    if isinstance(part, Polygon) and part.area > (
                        0.00000006 if kind == "water" else 0.0000008
                    ):
                        self.add(part, kind, relation=not area.from_way())

    def way(self, way):
        tags = way.tags
        water = tags.get("waterway")
        if water in ("river", "canal", "stream"):
            kind = "vistula" if water == "river" and tags.get("name") == "Wisła" else water
        elif tags.get("highway") in ("motorway", "trunk", "primary", "secondary", "tertiary"):
            kind = "collector" if tags.get("highway") == "tertiary" else "artery"
        else:
            return
        coords = [(n.lon, n.lat) for n in way.nodes if n.location.valid()]
        if len(coords) != len(way.nodes) or len(coords) < 2:
            return
        shape = LineString(coords)
        if shape.is_valid and shape.intersects(self.bounds):
            for part in shapely.get_parts(shape.intersection(self.bounds).simplify(0.00004)):
                if isinstance(part, LineString) and part.length > 0:
                    self.add(part, kind)


def extract(pbf, data, catalog):
    with pbf.open("rb") as stream:
        catalog["context_sha256"] = hashlib.file_digest(stream, "sha256").hexdigest()
    cells = shapely.from_geojson((data / catalog["layers"]["cells"]["file"]).read_bytes())
    bounds = box(*cells.bounds).buffer(0.015).envelope
    handler = Context(bounds)
    handler.apply_file(
        str(pbf),
        locations=True,
        filters=[
            osmium.filter.KeyFilter(
                "type", "place", "waterway", "natural", "leisure", "landuse", "highway"
            )
        ],
    )
    if not handler.features:
        raise ValueError("No map context found. Check the regional OSM extract.")
    catalog["context_counts"] = {
        "water_relations": sum(
            f["properties"].get("relation", False) and f["properties"]["kind"] == "water"
            for f in handler.features
        ),
        "vistula_lines": sum(f["properties"]["kind"] == "vistula" for f in handler.features),
    }
    print("Map context", catalog["context_counts"])
    catalog["layers"]["context"] = asset(
        data,
        "context",
        "geojson",
        encode({"type": "FeatureCollection", "features": handler.features}),
    )
