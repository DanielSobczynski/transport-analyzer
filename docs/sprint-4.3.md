# Sprint 4.3 — Outbound population accessibility

Run from the repository root. Supply the timestamped grid folder from Sprint 4.1.
Multiple space-separated paths after --grid produce comparable tables keyed by grid and origin_idx.

```powershell
python -m transport_analyzer.accessibility.population --grid "$grid"
```

The input consists of summary.json, cells.parquet and coverage.csv. No routing run is required.
For comparisons the snapshot, access build, date, departure, deadline and population base
must match. Use the same boarding policy and transfer rules across scenarios. The grid
summary does not record those settings, so check the source scenarios when comparing.

## Definition

For each whole second, sum the population of cells first reached at that second.
A cumulative sum yields the population within each time budget. Equal arrivals enter together.
The denominator includes every resident of the selected area, even for unattached cells.
City membership follows the demand point. Outside_city covers only the remainder of the
analytical extent. Extent includes both. These measures describe destinations reachable
from one origin. They do not measure inbound access to that origin or passenger demand.

Walk_only uses direct walking. Via_transit requires a ride. Combined uses the minimum
per cell, with ties assigned to walking. The modes overlap.

## Reading the timestamped output under data/reports/accessibility/population

- thresholds.csv gives cumulative counts and shares at 15, 30, 45 and 60 minutes.
  New residents are the difference from the preceding threshold. The first interval
  includes the origin. Counts are reconciled against coverage.csv.
- curves.csv samples each cumulative distribution at whole minutes, including zero.
- targets.csv gives the earliest second at which the cumulative population reaches
  ceil(total population × target percentage / 100). A blank duration with not_reached
  indicates that the threshold was not attained within the scenario horizon.
- Three SVG charts per origin show the minute samples. Use targets.csv for exact times.
- summary.json retains input metadata and target percentages.

The output directory is published only after all inputs pass validation.
