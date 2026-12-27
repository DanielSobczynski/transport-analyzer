# Sprint 1.3 | GTFS quality audit

Run from the repository root in the active editable environment.

```powershell
python -m pip install -r requirements-quality.txt
python -m transport_analyzer.gtfs.quality data/raw/gtfs/20261221T225508Z-d252decd
python -m pytest -q
```

Replace the directory name for another acquisition. Source archives remain unchanged. Output files in data/reports/<snapshot>/quality are regenerated on every run. The reference report uses acquisition 20261221T222328Z-d6fff558. Compare content hashes before comparing acquisitions.

## Interpretation

This audit expects the eight named tables and columns found in the Kraków pilot. Missing required inputs stop the run. It is not a general GTFS conformance validator. It verifies the local acquisition first. Each operator is loaded into a separate DuckDB database. Each check is counted once per feed in summary.json when it has a positive count. See checks.csv for affected rows or duplicate groups. The process exits with code 1 after reporting any blocking rule. Warnings require review. Spatial differences are a separate diagnostic.

The timeline sorts numeric stop sequences per trip and compares the current arrival with the previous departure in service-day seconds. Negative dwell compares departure with arrival at one stop. A missing event time blocks this pipeline pending review. Sequence gaps are allowed. A shuffled input file is valid.

shared_stops.csv contains one row per nonempty stop code across at least two feeds. Distances use EPSG:2180 and the farthest cross-feed pair per code. Summary statistics use strictly positive maxima and inclusive linear percentiles. Counts above thresholds overlap. offsets.geojson connects the selected coordinates in longitude and latitude. These lines show discrepancies, not pedestrian paths. In QGIS filter on "max_m" > 25. Never use these lengths as transfer times.

## Reference results

123 checks, zero blocking rules, one warning for two tram stops without calls (PH and PT). Keep both in the source inventory and exclude them from scheduled boarding candidates until used. Of 619 shared codes, 423 coincide and 196 differ. Median positive offset 5.69 m, P95 23.92 m, maximum 70.50 m at Wały Wiślane 514-02. Inspect the ten codes above 25 m first. This review threshold does not authorize automatic merges. Retain (feed, stop_id), original coordinates and match evidence in the next sprint.

Source: [ZTP Kraków](https://gtfs.ztp.krakow.pl/), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Derived audit and comparison geometries by Transport Analyzer.
