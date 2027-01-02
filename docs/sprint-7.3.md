# Matched first boarding profiles

Requires Sprint 7.1, the 7.2 reference directory and the original access build. Run from repository root.

```powershell
python -m transport_analyzer.temporal.boarding --access "$access" --reference "$boarding"
```

The workflow reads config/temporal.toml, ignoring the three pilot origins for analysis. Each scenario covers every demand point. It uses the reference pickup policy and the snapshot and GTFS build recorded in access/summary.json. A date or time that omits the reference observation will fail verification. Before export the model compares all nine reference rows, including conditional mean times.

## Interpretation

* comparison.csv has one row per area, budget and scenario. delta_pp measures change in population coverage relative to the baseline date at the same time. among_walk_pct divides the boardable population by the population with a baseline walk inside the budget. A blank indicates an empty denominator.
* persistence.gpkg stores hits_5, hits_10 and hits_15, the numbers of sampled scenarios with a feasible first boarding. Classify sample_15 in QGIS. For points with baseline walking access, all, some and none describe success across the sampled windows. The remaining categories preserve the walking diagnostics from Sprint 7.1.
* persistence.csv aggregates residents by category separately for the city and the rest of the study area. Missing categories have zero residents.
* summary.json documents the dates, starts, reference build and policy.

These observations measure schedule availability, regardless of destination. Each date and start has equal weight. Repeated timetables can therefore carry additional weight. A sample of four dates and five starts cannot establish year-round exclusion. Mean waiting time excludes unsuccessful attempts. The total budget includes the first walk.
