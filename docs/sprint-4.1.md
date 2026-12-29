# Sprint 4.1–4.2 — Population grid and cumulative isochrones

Run from the project root using an existing multimodal output or a single departure
subdirectory from a profile. The scenario needs all four thresholds and at least one hour.

```powershell
$result = "data\reports\routing\multimodal\20261229T135415136040Z"
python -m transport_analyzer.accessibility.grid --scenario "$result"
```

The exporter looks up the population grid in config/study_area.toml.
It aligns unique grid_id values, checks demand identifiers, year, population, city
membership and containment, then assigns each point's travel times to its cell.
All layers use EPSG:2180. Every output gets its own UTC folder under
data/reports/accessibility/grid.

## Outputs

- cells.parquet preserves polygon geometry and routing fields for subsequent analysis.
- accessibility.gpkg contains cells, poi, origin and isochrones.
- coverage.csv reconciles three modes at four thresholds against the saved scenario.
  Each row contains cell counts and cumulative population and POI totals for
  both the full extent and Kraków. Modes overlap. Never sum them.
- summary.json records source identifiers, horizon and exclusive cell counts.

In QGIS open the cells layer, then use Layer Properties → Symbology → Style →
Load Style and choose styles/accessibility_cells.qml. Draw origin above cells.
Toggle POIs separately. Filter isochrones by minutes to view a single threshold.

## Interpretation

Classify exact seconds before displaying minutes. The first interval includes zero
and every interval includes its upper limit. Values over 60 minutes are finite
arrivals before or at the deadline. Unreached means no modelled arrival within
the scenario horizon, including possible network attachment failures.

Isochrones dissolve selected population cells at 1 mm precision. Each threshold
includes earlier thresholds. Empty selections have no geometry row. No smoothing
or gap filling is applied. These polygons describe sampled population locations.
Unobserved land can create gaps. A cell represents its demand point, and its city
membership follows that point. POIs use their own routing times and may fall
outside the dissolved cells. Do not count POIs by intersecting those polygons.
