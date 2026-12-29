# Sprint 3.4 — Walking transfer relaxation

Use the original connection window and the matching Sprint 2.6 transfer directory.

```powershell
python -m transport_analyzer.routing.footpaths --window "$window" --transfers "$transfers" --origin 508-01
```

The driver policy and configured transfer minimum are the defaults. Override
with --policy regular or --minimum 60. The loader checks snapshot, build,
walking speed, radius and array layout. Recompute each effective walking cost
as max(walk_s, minimum) so a sensitivity run can reduce the original minimum.

## State and invariants

Maintain separate times for arrival, earliest permitted boarding and actual
alighting. Only an improved legal alighting at u triggers outgoing transfer
relaxation. For each arc u to v, lower boarding readiness at v to the earlier
of its previous value and arrival at u plus the effective cost. Do not write
a vehicle arrival at v or traverse another arc before riding again. This also
keeps an earlier walking option from suppressing a later alighting that can
legitimately start a new walk. Zero-time changes can unlock same-time departures.
Continuation aboard a reachable instance is independent of boarding readiness.

Starting at the origin does not trigger a transfer walk. Reached keys include
the origin and eligible vehicle arrivals only. Initial walking and final walking
belong to Sprint 3.5. Provisional stop identities and the Sprint 2.6 graph remain
unchanged. No route-specific GTFS transfer exceptions are applied.

## Interpreting the report

The same-stop baseline uses the same policy and minimum. Adding optional arcs
must retain all existing trip instances and cannot worsen a previous arrival.
The command checks these conditions on every query. New stops count additional
physical keys. Earlier stops count improved times among previously reachable
keys. Largest gains lists at most five of those improvements. Scan time excludes
loading and baseline computation. It is not a full query benchmark.
