# Sprint 7.1 — Walking access to transit stops

## Question

What share of residents can walk from their population grid point to at least one stop with scheduled calls in the GTFS snapshot within 5, 10 or 15 minutes?

Run from the repository root with the existing spatial environment.

```powershell
python -m transport_analyzer.accessibility.coverage --access data/processed/access/20261229T100316601032Z
```

The input directory must contain demand.parquet and summary.json from network.access. Directed walking times include connectors and are rounded up to seconds upstream. A threshold includes arrivals exactly on the boundary. The search must cover the longest budget at the recorded speed (1,200 m at 4.8 km/h).

## Outputs

Each run creates a UTC directory in data/reports/coverage. Use coverage.csv for statistics and the demand layer of coverage.gpkg for QGIS (point geometry, EPSG:2180). Categorise by status_5, status_10 or status_15. The summary records the source snapshot and access build.

| Status | Meaning |
| --- | --- |
| covered | The baseline walk reaches at least one stop within budget. |
| alternative_only | Only the alternative connection to the main component meets this budget. Review barriers before accepting it. |
| no_link | The point is attached but neither available connection reaches a stop within budget. |
| unsnapped | The grid point has no network attachment. Access is unknown. |

Coverage is 100 times the population in covered cells divided by the entire population of the selected area, including unsnapped cells. An empty population yields a blank percentage. City and outside_city partition the study area by the existing in_city flag. The outside area is limited to the study extent. Never sum the three rows together.

Reference totals for 15 minutes from the original access summary are 1,014,825 of 1,162,391 residents overall and 773,811 of 800,873 in Kraków. The original no_link_residents includes alternative_only. Add these two output categories to reconcile the old total.

## Interpretation

This is a screening indicator of physical access. Service dates, boarding rules, frequency, waiting time, destinations, income and car availability are outside its scope. A nearby stop can have no suitable departures. Network gaps and the study boundary can depress coverage. Do not interpret uncovered residents as transport-poor.

## Next steps

1. Measure whether a person leaving home at a given time can walk to a stop and board a scheduled departure within a fixed total budget.
2. Compare repeated departures by area and day, using population weights and separate quality flags.
3. Map persistent gaps and inspect sample routes before interpreting them.
