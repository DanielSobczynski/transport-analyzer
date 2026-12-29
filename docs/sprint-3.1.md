# Sprint 3.1 — Earliest arrival

For a fixed origin, destination and start time, minimize arrival time at the
destination over feasible journeys. An empty feasible set means unreachable
within the supplied timetable. Use seconds since service-day midnight.

## Check the spatial input

Run `python -m transport_analyzer.network.check_access --access "$access"` on
a completed 2.7 build. The read-only audit checks key uniqueness and compares
both directions by point_idx and physical_key. Counts of unmatched keys and
cost differences are diagnostics. Directed edges or different walking limits
can produce legitimate asymmetry. The maximum difference covers shared pairs.
A difference below one millimetre can result from floating-point arithmetic.

## Paper exercise

Leave at 07:30. Walk two minutes to A or six to B. Changing at C requires
120 seconds. From D it takes four minutes to reach the destination.

| Trip | From | To | Departure | Arrival |
|---|---|---|---|---|
| direct | A | D | 07:33 | 08:02 |
| feeder | B | C | 07:36 | 07:45 |
| early | C | D | 07:46 | 07:52 |
| express | C | D | 07:47 | 07:55 |

Before running the example, write down the earliest arrival at C, the earliest
time ready to board at C and the best door arrival. Repeat for a start one
second later and for a 60-second minimum with the original start.

```powershell
python -m transport_analyzer.routing.lesson
python -m transport_analyzer.routing.lesson --start 07:30:01
python -m transport_analyzer.routing.lesson --minimum 60
```

## Worked solution

Arrival at C is 07:45. The passenger is ready at 07:47. Equality permits
boarding. The express improves the best arrival at D from 08:02 to 07:55.
The door arrival is 07:59. A one-second delay misses the feeder and leaves
08:06 as the only option. A 60-second minimum permits the early ride and
gives 07:56.

The reference enumerates all feasible chains on this tiny acyclic timetable.
Every row is a separate vehicle. Initial boarding and final egress do not
incur a transfer minimum. Direct walking and through rides are outside this
exercise. Use the results as regression targets for a chronological scan.
Avoid enumerating full journey chains on the regional network.
