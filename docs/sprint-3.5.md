# Sprint 3.5 — Point-to-point travel times across the study area

Run from the repository root using the original 1.6 window and 2.7 access build.

```powershell
python -m transport_analyzer.routing.multimodal --window "$window" --access "$access" --near 508-01
```

The unique called stop code selects the nearest populated demand centroid by
straight-line distance in EPSG:2180. The smallest point index wins a tie.
Selection does not filter on network coverage. Check offset_m and initial_stops.
Use --point 123 instead of --near to select any point_idx in the same access
build. The scenario starts at the window start and ends at the earlier of the
window end and the configured maximum journey duration.

## Computation

Seed all eligible pedestrian access times without a change penalty. Scan
scheduled rides and transfer walks using the selected boarding policy.
Retain legal alighting times independently of initial stop arrival labels.
For each destination minimize alighting time plus the directed egress cost.
This transit option always includes a vehicle leg. Independently search the
directed walking graph from the origin and add both connectors before rounding.
Pure walking may use the whole time horizon. The 1200 m default limits each
access and egress leg separately. The origin itself has walking time zero.

## Outputs and interpretation

Each run creates a new UTC folder under data/reports/routing/multimodal.
summary.json includes build IDs, scenario settings and cumulative counts.
initial_stops.csv lists access candidates, even when no feasible departure
exists. demand.parquet and poi.parquet preserve the source point geometry.
walk_s, transit_s and best_s are elapsed seconds. Null means unreachable within
the scenario. best_mode prefers walking on a tie. Use is_origin to locate the
start. In QGIS filter on "best_s" <= 1800 for a 30-minute point catchment.
Join the demand layer to population_125m.parquet by grid_id for a grid map.

Combined counts each point once at its best time. Subtract walk_only from
combined for the incremental reach of public transport at a fixed threshold.
The city subset reflects destination locations. Resident counts use entire
cell populations at centroids. POI totals include all input categories.
Do not interpret outward catchments as inbound commuter flows. No alternative
snaps, geocoding, journey reconstruction or polygon interpolation are included.
