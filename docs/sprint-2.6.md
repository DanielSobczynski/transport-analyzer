# Sprint 2.6 — Directed pedestrian transfers

Run from the repository root with an existing Sprint 2.4 snapping directory.

```powershell
python -m transport_analyzer.network.transfers --snap "$snap" --trace 47 48
```

The optional trace takes physical keys from this specific GTFS build. Confirm their
names before reuse on another build. Keep all Sprint 2.5 provisional keys separate.
Rebuild dependent products after any approved GTFS correction.

## Algorithm

Use physical stops with calls anywhere in the feed and a valid connector.
Query unordered pairs within the configured maximum walk radius using cKDTree.
Straight distance is a lower bound for the projected polyline including both
connectors. Skip different weak components. Run bounded directed Dijkstra once
per distinct candidate origin node. Each run retains one distance vector.
Convert graph seconds to metres at the constant build speed, add both connectors
and enforce the inclusive budget. Allow 0.1 micrometre of floating point noise.
Round the whole walking duration up after stabilizing nanosecond precision.

Transfer readiness is max(walk_s, min_transfer_s). The graph models potential
walks between distinct physical keys. The router must handle same-key changes
using the minimum, remaining aboard without penalty, pickup and drop-off rules,
service dates, timetable feasibility and any explicit GTFS transfer exceptions.
Do not chain transfer arcs to bypass the total walk budget. A shared node does
not merge keys. Local components and provisional stops remain eligible.
No outgoing arc does not imply absence of transit service.

## Outputs in data/processed/transfers

- transfers.parquet contains directed from_stop and to_stop physical keys,
  network_m excluding connectors, total_m including both, walk_s and transfer_s.
- transfer_stops.parquet includes all called stops with incoming and outgoing counts.
- transfers.npz stores adjacency by original one-based physical key, with row zero
  unused. For key k slice to_stop, walk_s and transfer_s from indptr[k] inclusive
  to indptr[k+1] exclusive. Unsnapped and unused stops have empty slices.
- summary.json counts unordered candidate pairs and directed accepted arcs.
  one_way_arcs counts arcs without an accepted reverse. no_outgoing and
  no_incoming include unsnapped stops.

With --trace the unrestricted shortest path is independent of the transfer budget.
For reachable pairs trace_nodes.csv lists graph nodes in travel order. For positive
length paths trace.parquet shows the walk including straight connectors and the
direct reference line if nonzero. Inspect with the original walk edges in EPSG:2180.
The model cannot establish the existence of a physical barrier or roadworks.
