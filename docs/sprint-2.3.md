# Sprint 2.3 — Pedestrian network topology

Run from the repository root with the two completed input directories.

```powershell
python -m pip install -r requirements-walk.txt
python -m transport_analyzer.network.topology --walk $walk --gtfs $gtfs
```

The walk directory contains nodes.parquet, edges.parquet and summary.json.
The integrated GTFS directory contains physical_stops.parquet and source_stops.parquet.
The command creates a new timestamped directory under data/processed/topology.
Keep it together with its input builds. Component labels and matrix indices are local to a build.

## Routing representation

Sort OSM IDs and use binary search with exact equality to resolve edge endpoints.
Reject self-loops, invalid costs and speed inconsistencies. For each ordered pair
keep the minimum time in seconds. Summing parallel edges would inflate travel time.
The source GeoParquet retains all alternatives. Rebuild the matrix if costs change.

- walk_seconds.npz stores directed SciPy CSR. Row i contains outgoing arcs from i.
- node_topology.parquet maps node_idx to node_id and retains EPSG:2180 point geometry.
- summary.json records graph statistics, build identifiers and proximity counts.
- stop_proximity.parquet retains GTFS point geometry and adds distances in metres.

Weak components ignore direction. Strong components require paths in both directions.
All components survive. A dead end has one distinct neighbour across both directions.
Clipping and genuine cul-de-sacs can both cause dead ends. An isolate has none.

## Inspect before snapping

Use EPSG:2180 x_m and y_m for Euclidean nearest-node queries. Count each physical
stop once if any mapped source has calls anywhere in the feed, independent of date.
The largest weak component is selected by node count. Ties use the first component
label. A nearest-node tie can return either candidate.

In QGIS filter stop_proximity.parquet with the following expression.

```sql
"has_calls" AND (NOT "nearest_main_wcc" OR "main_wcc_m" > 100)
```

Compare nearest_m and main_wcc_m against the original walk edges. A nearby node
may be across a fence or river. A long segment may pass a stop even if both endpoints
are distant. Inspect the buffered study boundary for regional stops outside the graph.
The 100 m threshold flags cases for review only. No connectors are created.
