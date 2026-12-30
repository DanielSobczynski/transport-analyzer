# Sprint 5.8 — Five-minute departure profiles

Run from the repository root with the grid and the timestamped pilot report used
in Sprint 5. Keep the original spatial builds, timetable, scenario and GTFS window.
Use the same temporal.toml as the pilot. Its starts are the regression checkpoints.

```powershell
python -m transport_analyzer.temporal.dense --grid "$grid" --temporal "$temporal"
```

The runner samples nominal local departure times from 06:00 through 22:00 inclusive.
Each search includes departures in [start, start + 3600) and arrivals up to the
deadline. The last query therefore needs data through 23:00. Do not mix in DST
transition dates. The pilot guard requires departures from A, M and T per window.
Sparse or missing feeds need investigation if the guard triggers.

A sorted daily block is sliced using binary search. Each origin reuses its direct
walking times. The engine runs a new transit scan at every start. Only combined
statistics are exported. No per-destination matrices are saved. The pilot run,
its maps and configuration are preserved.

## Outputs

Each successful run creates a UTC folder in data/reports/dense.

- Open profiles.html directly in a modern browser. This self-contained output
  includes the data. The file in web is only a build template. Move the cursor,
  use arrow keys on the slider, or toggle overlapping days.
- profiles.csv contains 193 cumulative observations per origin, day and budget.
  Residents and POIs cover the full extent. City fields restrict destinations
  to Kraków. POI counts include transport stops.
- sensitivity.csv contains 192 within-day changes per series. Delta is the
  value at to_start minus the value at from_start. No overnight differences.
- statistics.csv has one row per metric, day, origin and budget. Percentiles use
  linear interpolation. SD uses n minus one. CV is 100 × SD / mean. Stability is
  a project-specific measure, 100 × P10 / P90. Zero denominators yield blanks.
  Equal zero or low accessibility must be interpreted alongside levels. Minimum
  and maximum steps are signed. Ties use the earliest departure.
- calendar.csv and summary.json document service counts and the run. The default
  plan checks all 240 pilot rows for cells, residents, city residents, POIs and
  city POIs. A mismatch prevents publication.

## Interpretation

Every departure gets equal weight. These are timetable outcomes, not realised
reliability, passenger demand or independent observations. Adjacent windows overlap.
A five-minute sample can narrow a discontinuity to an interval. Check exact
boarding cutoffs using the routing profile module. The time of an event at a
stop need not equal the latest feasible departure from the origin centroid.
