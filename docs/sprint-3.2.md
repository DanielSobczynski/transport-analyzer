# Sprint 3.2 — Basic Connection Scan Algorithm

Run from the repository root. The default exercise reuses the Sprint 3.1 timetable.

```powershell
python -m transport_analyzer.routing.csa
python -m transport_analyzer.routing.csa --start 07:30:01
python -m transport_analyzer.routing.csa --minimum 60
python -m transport_analyzer.routing.csa --window "$window" --origin 508-02
```

## Labels and ordering

Input rows are departure seconds, arrival seconds, origin key and target key.
Keep service-day seconds beyond midnight. Only the initial walking times allow
immediate boarding. After reaching a stop by vehicle, update its physical arrival
and take the earlier of previous boarding readiness and arrival plus the minimum.
The previous value might represent a direct walk from the origin. Alighting
at the destination incurs no change penalty.

Process batches of equal departure time. Index each batch by origin, then queue
origins already ready. A zero-duration ride with zero minimum can unlock another
departure in the same batch. Pop each origin's outgoing list once. This handles
cycles and avoids relying on arbitrary ordering of ties. With hash tables the
expected runtime is linear in rows plus initial labels. Auxiliary memory depends
on labelled stops and the largest batch. The CLI additionally materializes input
columns for the diagnostic. Trace snapshots are only for the tiny exercise.

## Verification

The exercise checks the answer against enumeration. Try 07:30:00, one second
later and the original start with a 60-second minimum. Expect 07:59, 08:06
and 07:56 respectively. The table displays best known future arrivals after
each departure batch.

## Regional smoke test

Point --window at a completed Sprint 1.6 directory in its original location.
The CLI resolves the unique stop code in the matching physical stop table.
Departures are in [start, end) and arrival at end is allowed. The start label
counts toward the total. scan_ms excludes file loading and row conversion.

This diagnostic allows immediate changes at the same physical key and ignores
pickup, drop-off and trip identity. It omits walking links and assumes the
passenger starts at the stop. These assumptions can bias results in either
direction. Do not publish the counts as passenger accessibility. Sprint 3.3
will distinguish staying on board from boarding a different vehicle.
