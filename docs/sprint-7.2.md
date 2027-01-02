# Sprint 7.2 — Scheduled first boarding

Run from the repository root after installing Sprint 7.1. Use the original access build, not the coverage report. The GTFS window must belong to the same snapshot and build.

```powershell
python -m transport_analyzer.accessibility.boarding --access "$access" --window "$window"
```

The observation starts at the window start. For each demand point and baseline stop link, retain departures at or after start + walk_s and at or before start + budget. The GTFS window excludes its end, so it must extend beyond the 15-minute threshold. The driver policy accepts pickup codes 0 and 3. Use --policy regular for code 0 only. No first-boarding buffer is assumed.

Count distinct dated trip instances across all reachable stops. A vehicle passing several stops on one trip counts once. The result measures available trips within a fixed budget, independent of direction or destination. It is neither a headway nor an hourly rate. No feasible alighting, transfer or useful destination is required. The earliest feasible departure wins, then the shortest walk, stop key and instance index. Wait equals elapsed time to first boarding minus the selected walk.

Each run writes a UTC directory in data/reports/boarding.

* boarding.csv contains population totals by area and budget. walk_covered = boardable + no_departure. The latter counts only people with a baseline walk inside the budget. two_plus_trips counts residents with at least two distinct options. boardable_pct uses all residents. Mean waiting and total boarding times are population-weighted among successful boardings only. Missing averages are undefined.
* boarding.gpkg contains the demand layer with trips_N and boarding_N at 5, 10 and 15 minutes. Alternative attachments, unsnapped points and missing links retain their Sprint 7.1 flags. board_s, wait_s, walk_s and identifiers refer to the first feasible boarding within 15 minutes. Times are seconds relative to the observation or durations. access_best_s is the shortest physical walk and may differ from walk_s.
* summary.json records window, date, departure, build identifiers and pickup policy.

Compare matched departures across multiple dates before interpreting persistent gaps. A single holiday observation cannot identify transport poverty.
