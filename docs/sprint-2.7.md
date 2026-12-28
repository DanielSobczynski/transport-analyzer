# Sprint 2.7 — First and last mile

Use the completed transfer build from the same project root.

```powershell
python -m transport_analyzer.network.access --transfers "$transfers"
```

The command follows the stored snapping and topology identifiers and creates a
timestamped directory under data/processed/access. Keep these builds together.

## Directed search

Access runs from a demand centroid or POI to a called GTFS stop. Egress runs from
a called stop to either point type. A reverse search from a stop on the transposed
graph gives original point-to-stop costs. Forward searches give egress. Group
stops by attached node and query a KD-tree of point attachment nodes within the
walking radius. Their straight-line distance is a lower bound for network length.
Run bounded Dijkstra once per candidate stop node per direction. Add both straight
connectors, enforce the inclusive budget and round the full duration up once.
Floating point tolerances match Sprint 2.6. No transfer penalty applies here.

A called stop has at least one call somewhere in the feed. Date, time, boarding
permissions, timetable feasibility and direct walking journeys are outside this
stage. Counts refer to provisional physical keys. The area boundary and snapping
quality can affect results.

## Output contract

- demand.parquet and poi.parquet preserve point IDs, EPSG:2180 geometries and a
  shared zero-based point_idx. Indices only apply to this build. Demand rows
  precede POI rows. Each direction adds count, best_s and alt_s fields.
- access.parquet and egress.parquet contain point_idx, physical_key, total_m
  and walk_s. Each row represents one feasible baseline walk.
- access.npz maps point_idx to one-based physical_key. egress.npz maps physical_key
  to point_idx, leaving row zero empty. For either file slice indices and walk_s
  from indptr[k] inclusive to indptr[k+1] exclusive. A missing row has an empty
  slice. Do not mix builds.
- summary.json separates reached points, unsnapped points and attached points
  without a link. Population totals use the same partition. City metrics use
  in_city. A zero count has a null best time.

## Sensitivity check

For local points only, test the nearest main-component node within the original
snapping tolerance. Keep stop attachments fixed. The alt_s fields contain the
best time in that hypothetical scenario. No alternative enters baseline routing.
Alternative-only counts are a subset of no_link. Check fences, roads and waterways
before considering changes. Missing links alone cannot establish transport exclusion.

In QGIS select potential access gaps with an alternative in the city using

```sql
"in_city" AND "access_count" = 0 AND "access_alt_s" IS NOT NULL
```
