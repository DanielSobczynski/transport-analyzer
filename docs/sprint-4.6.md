# Sprint 4.6 — Spatial validation and cartography

Run from the repository root with a Sprint 4.1 grid, the original scenario and
its processed builds. No changes are made to input data or routing labels.

```powershell
python -m transport_analyzer.accessibility.validation --grid "$grid"
python -m transport_analyzer.accessibility.validation --grid "$grid" --pbf "$osm" --targets 33889
```

The example target refers to the Pychowice test case from 25 December 2026,
departing at 07:30 from point 15822. The saved result was 1446 seconds,
one transfer and arrival at 07:54:06. Check line 112, a 206-second transfer
and line 164 in journey_33889/steps.csv. For other scenarios choose reachable
point indices from the same grid. Reconstruction verifies internal consistency.
Independent external validation needs a timetable or observation from that date.

## Reading the timestamped folder in data/reports/accessibility/validation

Load validation.gpkg in QGIS. Apply styles/validation.qml to diagnostics.
Draw neighbours above the cells and the city outline without hatching.
Layers without flagged pairs are omitted. Inspect pairs.csv by descending jump_s.

- Rook neighbours are identified in EPSG:3035 using original 125 m cell centres
  within 0.5 m tolerance. Corner contacts and gaps are excluded.
- time_jump flags absolute best-time differences of at least --jump-s (default 600).
  reach_edge flags a finite time next to a missing one. Inspect local barriers,
  stop placement and departure timing before editing data. No smoothing is applied.
- With a snapped origin, unrestricted directed Dijkstra checks every saved demand
  walking label after applying the original horizon. full_walk_s includes connectors.
  The over_horizon, different_wcc, no_directed_path and unsnapped codes refer to
  direct walking. If the origin is unsnapped the graph check is skipped.
  A disconnected walk can coexist with a feasible transit journey. unreached.csv
  restricts counts to missing combined arrivals. Walking diagnostics alone cannot
  establish why a transit journey is missing.

## Optional Wisła inspection

Supply the exact PBF used for the walking build. Its digest is checked first.
The reader selects named Wisła river ways and compares their centreline with
walking segments in batches. The river_edges layer keeps one record per way
and segment, combining opposite directions. Filter "check" = 'inspect' to review
contacts without a positive bridge or tunnel tag against imagery or ground truth.
A contact may be a touch. A tag does not prove a valid crossing. Coverage depends
on OSM naming and geometry. No claim is made about vehicle paths, off-network
connectors or unnamed river branches. Omit --pbf to skip this step.
