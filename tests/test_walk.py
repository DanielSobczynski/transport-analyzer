import geopandas as gpd
import numpy as np
import osmium
import pytest
from shapely.geometry import box

from transport_analyzer.network.walk import directions, extract


@pytest.mark.parametrize(
    "tags,expected",
    [
        ({"highway": "motorway"}, ()),
        ({"highway": "path", "foot": "no"}, ()),
        ({"highway": "service", "access": "private"}, ()),
        ({"highway": "service", "access": "private", "foot": "yes"}, (1, -1)),
        ({"highway": "cycleway"}, ()),
        ({"highway": "primary", "sidewalk": "separate"}, ()),
        ({"highway": "primary", "sidewalk": "both"}, (1, -1)),
        ({"highway": "residential", "oneway": "yes"}, (1, -1)),
        ({"highway": "steps", "oneway:foot": "-1"}, (-1,)),
        ({"highway": "path", "foot:backward": "no"}, (1,)),
        ({"highway": "pedestrian", "area": "yes"}, ()),
    ],
)
def test_access(tags, expected):
    assert directions(tags) == expected


def test_pbf_to_geoparquet(tmp_path):
    pbf = tmp_path / "test.osm.pbf"
    with osmium.SimpleWriter(str(pbf)) as writer:
        for i in range(1, 8):
            tags = {2: {"highway": "crossing"}, 4: {"barrier": "wall"}}.get(i, {})
            writer.add_node(
                osmium.osm.mutable.Node(id=i, location=(19.9 + i * 0.001, 50.05), tags=tags)
            )
        writer.add_way(
            osmium.osm.mutable.Way(
                id=100, nodes=[1, 2, 3, 4, 5, 6, 7], tags={"highway": "footway"}
            )
        )
        writer.add_way(
            osmium.osm.mutable.Way(
                id=101, nodes=[2, 5], tags={"highway": "steps", "oneway:foot": "yes"}
            )
        )
    boundary = tmp_path / "area.gpkg"
    gpd.GeoDataFrame(geometry=[box(19.9, 50.04, 19.9065, 50.06)], crs=4326).to_file(boundary)
    out = tmp_path / "result"
    report = extract(pbf, boundary, out, 4.8, 0)
    nodes = gpd.read_parquet(out / "nodes.parquet").set_index("node_id")
    edges = gpd.read_parquet(out / "edges.parquet")
    assert nodes.crs.to_epsg() == edges.crs.to_epsg() == 2180
    assert set(nodes.index) == {1, 2, 3, 5, 6}
    assert nodes.loc[2, "crossing"] == "yes"
    assert report["segments"] == 4
    assert report["directed_edges"] == len(edges) == 7
    assert set(zip(edges.u, edges.v, strict=True)) == {
        (1, 2),
        (2, 1),
        (2, 3),
        (3, 2),
        (5, 6),
        (6, 5),
        (2, 5),
    }
    assert np.allclose(edges.length, edges.length_m)
    assert np.allclose(edges.walk_s, edges.length_m * 0.75)
    for row in edges.itertuples():
        assert row.geometry.coords[0] == nodes.loc[row.u].geometry.coords[0]
        assert row.geometry.coords[-1] == nodes.loc[row.v].geometry.coords[0]
