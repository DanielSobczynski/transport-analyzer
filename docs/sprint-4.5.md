# Sprint 4.5 — Transit accessibility gain

Use a Sprint 4.1 grid folder with cells.parquet, summary.json and coverage.csv.
The command runs without rerouting or reading the POI classification.

```powershell
python -m transport_analyzer.accessibility.gain --grid "$grid"
```

Each successful run writes a UTC folder under data/reports/accessibility/gain.
Load gain.gpkg in QGIS and apply styles/transit_gain.qml to the gain layer.
Use gain.parquet for further analysis. The source metadata is retained in summary.json.

## Two time scales

The scenario horizon is the full interval from start to deadline. The threshold
is the travel time budget selected for analysis. A 75-minute walk and 45-minute
combined journey save 30 minutes in a 120-minute scenario. That cell contributes
to new_45 and new_60. Its saving is unknown in a 60-minute scenario where the walk
was cut off. Always compare equivalent horizons.

The gain_band field describes the full horizon. Walk_best includes ties and walking
destinations without a qualifying ride. Positive bands have inclusive upper bounds
of 10, 20 and 30 minutes, followed by over_30. Transit_only means the model found a
ride-based journey but no finite direct walk within the horizon. Unreached means no
modelled arrival. Both cases leave saved_s and saved_min null. Network disconnection
and failed snapping can also produce missing walks.

Filter "new_60" = 1 to map all destinations newly within an hour. Use "best_s" <= 3600
to show all destinations reached in an hour with their full-horizon savings.
Equivalent flags exist for 15, 30 and 45 minutes.

## Tables

bands.csv gives cell and resident counts by full-horizon class. thresholds.csv
reports Kraków, the remaining study area and their union. For each budget t,
extra_residents counts residents of cells where best_s <= t and walk_s is either
missing or greater than t. The program checks this against the difference between
combined and walk-only population and reconciles each mode with coverage.csv.
extra_share_pct divides additional population by combined reachable population.

weighted_saved_min = sum(population × saved_s) / (60 × comparable_residents).
The base includes all destinations reached by t with finite walking time anywhere
in the scenario horizon, including zero savings. Empty denominators yield blank
values. transit_only_residents counts the remaining reachable population.
These are outbound accessibility indicators weighted by destination population.
They cannot be interpreted as measured passenger savings, trips or ridership.
