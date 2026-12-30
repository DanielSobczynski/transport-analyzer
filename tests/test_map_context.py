import json

import pytest

pytest.importorskip("osmium")

from transport_analyzer.accessibility.context import extract


def test_local_layers(tmp_path):
    source = tmp_path / "test.osm"
    source.write_text(
        """<osm version="0.6">
<node id="1" lat="50" lon="19.9"><tag k="place" v="town"/><tag k="name" v="Miasteczko"/></node>
<node id="2" lat="50.02" lon="19.92"/>
<node id="3" lat="50" lon="19.93"/>
<node id="4" lat="53" lon="21"><tag k="place" v="town"/><tag k="name" v="Remote"/></node>
<way id="10"><nd ref="1"/><nd ref="2"/><tag k="waterway" v="river"/></way>
<way id="11"><nd ref="1"/><nd ref="3"/><tag k="highway" v="primary"/></way>
<way id="12"><nd ref="1"/><nd ref="2"/><nd ref="3"/><nd ref="1"/><tag k="leisure" v="park"/></way>
</osm>""",
        encoding="utf-8",
    )
    (tmp_path / "cells").write_text(
        '{"type":"Point","coordinates":[19.91,50.01]}', encoding="utf-8"
    )
    catalog = {"layers": {"cells": {"file": "cells"}}}
    extract(source, tmp_path, catalog)
    data = json.loads((tmp_path / catalog["layers"]["context"]["file"]).read_bytes())
    assert sorted(f["properties"]["kind"] for f in data["features"]) == [
        "artery",
        "green",
        "place",
        "river",
    ]


def test_split_water_relation_with_island(tmp_path):
    from shapely.geometry import shape

    source = tmp_path / "river.osm"
    nodes = [(0, 0), (2, 0), (2, 2), (0, 2), (0.5, 0.5), (1, 0.5), (1, 1), (0.5, 1)]
    xml = '<osm version="0.6">' + "".join(
        f'<node id="{i}" lon="{x}" lat="{y}"/>' for i, (x, y) in enumerate(nodes, 1)
    )
    xml += """
<way id="10"><nd ref="1"/><nd ref="2"/><nd ref="3"/></way>
<way id="11"><nd ref="3"/><nd ref="4"/><nd ref="1"/></way>
<way id="12"><nd ref="5"/><nd ref="6"/><nd ref="7"/><nd ref="8"/><nd ref="5"/></way>
<way id="13"><nd ref="1"/><nd ref="3"/><tag k="waterway" v="river"/><tag k="name" v="Wisła"/></way>
<relation id="20">
<member type="way" ref="10" role="outer"/><member type="way" ref="11" role="outer"/>
<member type="way" ref="12" role="inner"/>
<tag k="type" v="multipolygon"/><tag k="natural" v="water"/>
</relation></osm>"""
    source.write_text(xml, encoding="utf-8")
    (tmp_path / "cells").write_text(
        '{"type":"LineString","coordinates":[[0,0],[2,2]]}', encoding="utf-8"
    )
    catalog = {"layers": {"cells": {"file": "cells"}}}
    extract(source, tmp_path, catalog)
    data = json.loads((tmp_path / catalog["layers"]["context"]["file"]).read_bytes())
    water = next(f for f in data["features"] if f["properties"]["kind"] == "water")
    assert shape(water["geometry"]).area == pytest.approx(3.75)
    assert catalog["context_counts"] == {"water_relations": 1, "vistula_lines": 1}
