# Sprint 2.2 | Local pedestrian network extraction

Run in the project root using the existing Sprint 2.1 environment. The importer needs the actual analytical boundary. If the previous step was a dry run, run it once without --check-only. The PBF remains in the GeoRoute directory.

```powershell
python -m pip install -r requirements-walk.txt
python -m transport_analyzer.settings --require-files
python -m transport_analyzer.network.walk --pbf "$osm"
```

Set $osm to the local path of the sorted regional OSM PBF. No download is performed. The node-location index covers the entire input, so RAM use can exceed the compressed file size substantially. Edges are written in batches. Progress reports count filtered OSM objects. The final Saved path identifies the completed UTC build in data/processed/walk.

## Spatial scope and topology

The default 1200 m buffer around the GeoRoute analytical extent is an initial edge-effect precaution. Change it with --buffer-m. Only complete consecutive segments covered by the buffered geometry are retained. The footprint does not guarantee coverage of every ZTP stop. Unmapped peripheral stops and disconnected components will need auditing. Keep every component and every intermediate OSM vertex for now. Shared OSM node IDs determine connectivity. A geometric intersection alone creates no link. Missing, blocked and out-of-bounds vertices break a chain.

## Access assumptions

This pilot accepts local streets, paths, pedestrian streets, footways, steps, tracks and tertiary roads by default. Primary and secondary roads need explicit pedestrian access or an attached sidewalk. Cycleways and bridleways require explicit pedestrian permission. A separate sidewalk excludes the carriageway unless attached sidewalks are also mapped. Polygonal plazas, motorways and motorroad=yes are omitted. Explicit foot permissions take precedence over general access. Wall, fence and hedge nodes block traversal unless foot access is explicit. Ordinary vehicle one-way tags are ignored. oneway:foot and directional foot restrictions control walking directions.

The model does not resolve conditional restrictions, opening hours, turn relations, inaccessible kerbs, side-specific crossing constraints, grade or signal waiting. It does not construct virtual connections across roads. A crossing attribute is descriptive. Review representative locations before accessibility analysis.

## Output contract

- nodes.parquet: OSM node_id, projected x and y, barrier, crossing, Point geometry.
- edges.parquet: (way_id, segment, direction) is the edge key. Segment is zero-based in the original way. Direction +1 follows source order, -1 reverses it. u and v are original 64-bit OSM IDs. Geometry runs from u to v. Parallel edges are preserved.
- Both GeoParquet layers use EPSG:2180. walk_s = length_m × 3.6 / speed_kmh. Keep fractional costs. Round up once per complete walking leg to avoid cumulative vertex-count bias.
- summary.json: source name, checksums, replication timestamp when present, speed, buffer, counts, directed highway mix and elapsed seconds. segment_km sums each retained source segment once, even if traversable both ways. Overlapping mapped ways may still double-count infrastructure. Missing references are counted across eligible source ways before clipping.

## Review

Load both Parquet layers in QGIS if the local GDAL build supports GeoParquet. Inspect river bridges, paths, a grade-separated intersection, and the two candidate Kostrze Kapliczka locations. The original source timestamps and SHA-256 digest should be recorded with the analysis.

Source attribution for derived OSM layers: [© OpenStreetMap contributors](https://www.openstreetmap.org/copyright), ODbL 1.0.
