# Sprint 3.8 – Routing performance and regression checks

Run from the repository root in an activated environment with the spatial and GTFS dependencies installed.

```powershell
python -m pip install -r requirements-walk.txt
$result = "data\reports\routing\multimodal\20261229T135415136040Z"
python -m transport_analyzer.routing.benchmark --scenario "$result" --near 833-01 517-01 --repeats 20
```

Use a full-window multimodal output. The reference origin is included automatically.
Each additional code selects the nearest populated centroid to a unique called platform.
The default comparison uses Stary Kleparz and Tyniec. Check offset_m in summary.json.
Pass --near with no codes for a reference-only run.

## Experimental design

Load the GTFS window, links, spatial frames, transfer arcs and walking graph once.
The load time excludes interpreter startup, reference reading and origin selection.
Operating system caches may already be warm. Run one untimed warm-up per origin
and cycle through origins in fixed order in one process. Keep the machine idle.
Use 100 or more repeats for a more stable estimate of the upper tail.

| Stage | Work |
| --- | --- |
| access | Select feasible initial boardings from precomputed walking links |
| csa | Scan connections with pickup, drop-off and transfer rules |
| egress | Minimise times over links from legal alighting stops |
| walking | Run directed Dijkstra and include endpoint connectors |
| aggregation | Combine modes and count residents and POIs for all thresholds |
| total | Measure the above stages together, excluding validation and export |

The median of totals can differ from the sum of stage medians. P95 uses linear
interpolation. Standard deviation uses the sample denominator n − 1. RSS measures
the entire process, including retained reference arrays. The maximum over post-query
samples can miss transient allocations. Compare only equivalent windows and machines.

## Validation and outputs

Check point IDs, CRS and geometries within 0.001 CRS units (metres in EPSG 2180).
Compare all reference walking, transit and best durations, mapping nulls to infinity.
Require zero origin cost, correct minima and non-decreasing counts by threshold.
Check all timed runs against their respective warm-ups. These checks detect regressions.
Independent validation against observed journeys requires separate evidence.

Each successful run writes report.md, summary.json, timings.csv and samples_ms.csv
under data/reports/routing/benchmarks in a UTC timestamped folder. Keep the source
scenario, processed builds and connection window available for reproduction.
