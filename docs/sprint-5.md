# Sprint 5 — Scheduled accessibility by departure time

## Run the experiment

From the repository root select the Sprint 4.1 Pychowice grid. Keep the original
multimodal scenario, its connection window, the DuckDB build and spatial inputs in place.
The runner reads the access build referenced by the grid. It does not choose newer feeds.

```powershell
python -m transport_analyzer.temporal.batch --grid "$grid" --calendar-only
python -m transport_analyzer.temporal.batch --grid "$grid"
$run = (Get-ChildItem data/reports/temporal -Directory | Sort-Object Name -Descending | Select-Object -First 1).FullName
python -m http.server 8001 --bind 127.0.0.1 --directory "$run/web"
```

Open http://127.0.0.1:8001/temporal.html. Choose an origin, budget and measure.
Click any value to open the corresponding combined map. The map shows whole-extent
totals and both destination measures. Return with the browser Back button.
Optionally check all arrays with Node from the project root using
`node "$run/web/verify.mjs" "$run/web/data"`.

## Design

1. Calendar. Apply calendar_dates exceptions and weekly service rules. Count scheduled
   trips by feed and service day. Require activity in A, M and T on selected dates
   and departures from each in sampled windows. This pilot guard cannot prove feed
   completeness. It also excludes legitimate periods without all three feeds.
2. Origins. Choose the closest populated centroid to each unique called stop code.
   Record the offset. Reject duplicate centroids, unsnapped origins and offsets above
   250 m as a pilot quality check. Edit config/temporal.toml to change the sample.
3. Departures. Use equal 60-minute windows and inclusive 15, 30, 45 and 60 minute
   arrival budgets. Departures are in [start, start + 3600). Include prior service
   dates when needed. Use nominal GTFS seconds. Avoid clock-change dates.
4. Comparison. Day labels are explicit experiment choices. The baseline is one
   Tuesday. Match by origin, start and budget. Deltas are scenario minus baseline.
   Percentage changes with a zero denominator are blank.
5. Variation. Compute sample SD and coefficient of variation across the selected
   departures within a day. This is schedule sensitivity, not observed punctuality
   or a representative estimate across all weekdays. Equal weights apply to the
   sampled starts. Repeated dates with identical results are not independent evidence.
6. Dashboard. Each successful run publishes a separate web folder within its UTC
   report. The existing Sprint 4.7 catalogue is preserved. All POIs include stops.
7. Batch. Reuse leg templates, loaded spatial data, walks per origin and GTFS windows
   per date and departure. The performance table times access, scan and egress together.

## Outputs

- calendar.csv records service-day trip counts. comparison.csv has one combined row
  per origin, date, departure and budget. variation.csv groups by origin, day and budget.
- performance.csv reports legs and reachable instances. summary.json records selected
  centroids, policy and reference checks. identical_sampled_days lists dates whose
  walk and transit arrays agree at every sampled origin and departure, including nulls.
- If the input scenario occurs in the sample, all its walking and transit labels are
  checked against the reference after clipping to one hour. Otherwise reference_checked
  is false. Use the original Pychowice scenario for regression checks.
- web/data/manifest.json includes all modes and the shared geometry. Binary assets
  with identical contents are reused. The dashboard reads this manifest locally.

The default dates cover the December 2026 holiday period and January 2027. Interpret
differences as comparisons of specific scheduled dates. Other factors such as school
breaks, timetable changes or temporary route changes may affect the results.
