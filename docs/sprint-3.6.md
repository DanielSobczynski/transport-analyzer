# Sprint 3.6 — Journey reconstruction

Run from the repository root with a completed Sprint 3.5 scenario.

```powershell
python -m transport_analyzer.routing.journey --scenario "$result"
python -m transport_analyzer.routing.journey --scenario "$result" --target 15822
```

The optional target is a point_idx from that scenario's demand or POI layer.
If omitted, the program selects the earliest transit winner whose reconstructed
journey includes a walk between stops. It falls back to the earliest transit
winner if no such walk exists. When no transit option wins, specify a reachable
point explicitly. An origin used as its own target gives a zero-second walk.

## Predecessor records

A ready label references an immutable prefix and the actual arrival time after
any walk. Boarding freezes this prefix with the boarding stop, departure time
and dated trip instance. Each through leg inherits the same boarding record.
A permitted alighting links back to that boarding. Later improvements cannot
overwrite earlier prefixes. Unwind the selected final alighting and reverse the
rides to recover travel order. Ties need not minimize transfers.

Replay uses the original time window, policy, minimum, spatial builds and origin.
Every transit duration, including unreachable points, must match the saved
transit_s column. For a walking winner the saved walk duration is reused.
The itinerary must sum to the saved best_s. A walk between different stops
uses actual rounded walking seconds. Waiting includes all slack until boarding,
including the unused portion of the minimum transfer time. In-vehicle dwell is
part of the ride. No time is counted twice.

## Output

Each run writes journey.json and steps.csv under data/reports/routing/journeys
in a UTC directory. Ride steps include physical stop keys, GTFS route labels,
trip UIDs, headsigns, service dates and instance indices. Times use service-day
hours, including hours over 24. This stage reconstructs scheduled events.
Street geometry, vehicle shapes and realtime delays are outside this export.
