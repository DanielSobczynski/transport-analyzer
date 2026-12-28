# Sprint 2.4 — Pedestrian node snapping

Run from the project root after the GeoRoute import and the topology audit.
Keep the original walk build for the speed consistency check.

```powershell
python -m transport_analyzer.network.snap --topology $topology
```

The optional flags are --stops-m 100, --demand-m 150 and --poi-m 100.
These initial inclusive limits are modelling assumptions. Compare sensitivity
before using them for equity analysis. The centroid allowance accounts for
displacement within a 125 m cell. It is independent of the total walking budget.

## Method

Build two cKDTree indices in EPSG:2180, one for all nodes and one for the largest
weak component. For each point find the nearest node, resolving equal distances
by lowest OSM ID. Query the second index for points nearest to smaller components.
Retain all rows and the original point location in projected coordinates.

- main and local identify accepted matches on the largest and other components.
- too_far leaves node_idx, node_id, connector_m and connector_s null.
- nearest_id and nearest_m describe the closest candidate regardless of acceptance.
- main_node_id, main_wcc_m and main_extra_m describe an alternative. The distance
  difference measures straight-line displacement only.
- node_idx refers to the exact topology build's walk_seconds.npz matrix.
- connector_s is a floating-point estimate at the configured speed. Include each
  connector once in the walking budget and round once at the end of the leg.

The review flag marks distances over 50 m, local candidates and rejected matches.
Distances are to vertices. Long segments, walls, rivers and platform access can
distort estimates. A match does not establish a legal pedestrian route. A missing
match does not establish transport exclusion. Keep GTFS stops eligible for
through travel even when a pedestrian connector is missing.

## Outputs

Each run creates a timestamped directory under data/processed/snapping containing
stops.parquet, demand.parquet, poi.parquet, stop_review_lines.parquet and summary.json.
Review lines are diagnostic straight segments, including rejected candidates.
Zero-length lines are omitted. Use the stops layer for the complete review set.

In QGIS filter stops with `"has_calls" AND "review"` and compare the candidate
lines with original OSM edges. Inspect points near the study boundary separately.
Called stops have at least one timetable call anywhere in the input feed.

Population percentages weight matches by residents, including local matches.
The city subset uses the imported in_city flag. Compare local_residents and
unmatched_residents before interpreting results.
