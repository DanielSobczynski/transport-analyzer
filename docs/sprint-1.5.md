# Sprint 1.5 | Scheduled service and clock windows

Use the editable installation and DuckDB from Sprint 1.4. Run from the project root.

```powershell
$snapshot = "20261221T225508Z-d252decd"
python -m transport_analyzer.gtfs.calendar $snapshot 2026-12-22 --start 00:00:00 --minutes 120
python -m transport_analyzer.gtfs.calendar $snapshot 2026-12-25 --start 00:00:00 --minutes 120
```

Substitute your snapshot folder. The newest completed integration for that snapshot is selected. Pass --build followed by its timestamp name to pin it. The database opens read-only. Each run refreshes data/reports/<snapshot>/calendar/<build>/<date>_<start seconds>_<minutes>.

## How to read the outputs

- services.csv aggregates scheduled trips by service and feed for the requested service date.
- daily_trips.parquet holds the complete requested service day, including hours above 24. This is the input to Sprint 1.6.
- window.csv counts overlapping trip instances by original service date and feed.
- window_trips.parquet holds those instances. Identify each using (service_date, trip_key). Times are signed seconds from midnight of the requested date. Add shift_s to each original GTFS event time in seconds.
- summary.json flags feed-days without scheduled trips. Check coverage before interpreting zeros. An intentionally idle service and missing data can look identical.

The active set is the union of weekday services in inclusive date ranges and additions, minus removals. Each service_key is scoped to the integrated build. This implementation expects the two calendar tables produced by Sprint 1.4. The window uses the first departure and final arrival. A trip overlaps if its start is earlier than the exclusive window end and its finish is later than the window start. The maximum final arrival determines how many earlier days to examine. A window may extend into tomorrow. A candidate may have no remaining boarding opportunity. Check pickup rules and actual connections during routing.

The clock is a nominal local timetable with 86400 seconds per day. Avoid elapsed-time analysis across daylight-saving changes. There are no live delays. Dates without sufficient source coverage remain flagged in the summary.

## Reference checks

On the December 2026 reference snapshot, 22 December has 16560 scheduled trips. The interval from midnight to 02:00 intersects 104 instances belonging to 21 December (94 A, 8 M, 2 T). The 25 December service day has 9812 trips. Its same clock window intersects 101 instances from 24 December. Tram dates begin on 21 December, so midnight on the first day may lack previous-day tram service.

Try the window from 23:30 on 21 December for 120 minutes. Compare the signed offsets and service dates with the midnight example. The same journey can appear in both windows. Never sum window counts to calculate daily departures.

Source: [ZTP Kraków](https://gtfs.ztp.krakow.pl/), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Derived counts by Transport Analyzer.
