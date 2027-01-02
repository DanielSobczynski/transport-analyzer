# Population-weighted first-boarding indicators

Run from the repository root with the Sprint 7.3 output folder. No routing rerun is needed.

```powershell
python -m transport_analyzer.accessibility.equity --temporal "$temporalBoarding" --boundary data/raw/georoute/analysis_boundary.gpkg
```

Omit --boundary to skip the edge diagnostic. The module reads comparison.csv, persistence.gpkg (demand layer) and summary.json. It checks scenario keys, population totals, monotonic hit counts, flags and the identity sum(population * hits) = sum(boardable across scenarios) for every budget and area.

## Reading equity.csv

For each threshold let P be total residents, W residents with a baseline walk, N sampled departure scenarios and S the sum of population times hit count.

* mean_pct = 100 S / (P N). This is average modelled coverage across equally weighted scenarios.
* among_walk_pct = 100 S / (W N). This separates scheduled availability among residents with a feasible baseline walk.
* walk_gap_pp = 100 (P - W) / P. Includes no_link, alternative_only and unsnapped. These counts are reported separately. This is a model gap, not an observed lack of infrastructure.
* schedule_gap_pp = 100 (W N - S) / (P N). The resident can walk to a stop but cannot board within the remaining time. It depends on walking duration and timetable alignment.
* mean_pct + walk_gap_pp + schedule_gap_pp = 100 before rounding.
* all_pct, some_pct and none_pct count the three baseline walkable groups as percentages of P. They sum to 100 W / P.
* gini_walk measures dispersion of hit counts among residents with baseline walking access, including those with zero hits. For population weights w and hits h it equals sum over i < j of w_i w_j abs(h_i - h_j) divided by W S. The implementation accumulates weighted differences over the sorted histogram. Missing values indicate a zero denominator. Equal low availability can have zero Gini. Always interpret alongside among_walk_pct.

distribution.csv gives baseline walkable population at each hit count from 0 to N. It excludes unresolved access and areas without a baseline link. Study area includes both city and outside_city.

## Boundary diagnostic

edge.csv splits only outside_city by distance to the analytical boundary in EPSG:2180. The edge band includes points within the walking budget converted to metres at the configured speed. The two bands partition the outside population at each threshold. The band width changes with the budget. This descriptive comparison does not establish a boundary artefact. Check feed scope, other operators, settlement density and walk network quality before making causal claims.

The observations are scheduled boarding opportunities. The study does not measure reliability, destination usefulness or year-round exclusion. Holiday and Sunday each receive a separate weight even if results coincide. Map data © OpenStreetMap contributors, ODbL 1.0. Population GUS NSP 2021. Timetables ZTP Kraków.
