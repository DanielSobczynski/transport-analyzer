# Sprint 3.3 — Trip continuity and boarding rules

Run from the repository root with a completed Sprint 1.6 directory.

```powershell
python -m transport_analyzer.routing.trips --window "$window" --origin 508-01
python -m transport_analyzer.routing.trips --window "$window" --origin 508-02 --policy regular
```

The origin code must identify one physical key. The query starts there at
the beginning of the window. Departures are in [start, end) and arrival at end
is allowed. The default change time comes from config/routing.toml. Override
it in seconds with --minimum for sensitivity analysis.

## Transition rules

Maintain earliest arrival and boarding readiness per stop and a set of reachable
dated trip instances. An initial arrival permits immediate boarding. A passenger
may board a new trip if pickup is allowed and the ready time is no later than
departure. The next leg of a reachable trip remains usable even at a stop that
forbids boarding or alighting. Only an allowed alighting updates stop labels.
An earlier arrival from another trip must not suppress continuation.

Use the Sprint 1.6 sort order with stop sequence preserved within same-time
legs of the same instance. Each departure batch links consecutive legs forward.
A queue resolves simultaneous boardings and changes without retroactive boarding.
The input must contain contiguous legs per instance. Instance indices are local
to a window. Do not mix arrays from different windows.

## Policy and limits

See [GTFS Schedule Reference](https://gtfs.org/documentation/schedule/reference/#stop_timestxt).
The driver scenario assumes successful coordination for code 3 and allows 0.
The regular scenario only allows 0. Both exclude 1 and assume no phone arrangement
for 2. Passing through a stop remains possible in both scenarios.

The report compares the Sprint 3.2 relaxed baseline, policy with zero change time
and policy with the selected minimum. Counts include the origin. later_than_relaxed
only compares retained keys. reachable_instances counts trips with at least one
usable leg departing within the window, including legs arriving after the deadline.
scan_ms measures the selected trip scan alone.

The model has no walking transfers, access, egress, interlining across distinct
instances or route-specific transfer exceptions. Counts represent provisional
physical keys and cannot be interpreted as door-to-door accessibility.
