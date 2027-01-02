# Sprint 7.5 — Screening for gaps in scheduled first boarding

Run from the repository root with the Sprint 7.3 report directory. Sprint 7.4 must be installed. The command reruns its accounting checks against the source, without rescanning GTFS.

```powershell
python -m transport_analyzer.accessibility.screening --temporal "$temporalBoarding"
```

The optional --grid argument defaults to data/raw/georoute/population_125m.parquet. The export joins point locations to the original EPSG:2180 polygons and checks one-to-one containment, population, city flag and centroid alignment (1 m tolerance). No row order assumption is needed.

## Map and table

Open screening.gpkg, layer cells, and load screening_15.qml in QGIS. Styles for 5 and 10 minutes are also provided. The suffix is the total walking and waiting budget. classes.csv includes all bands, even empty ones. share_pct uses all residents of the selected area. The study area includes city and outside_city.

For each baseline walkable grid point, hits divided by scenario count gives the successful first-boarding share. pct_N is null without baseline walking access. The thresholds are fixed descriptive intervals for comparing places and budgets, not empirical quartiles or official transport exclusion standards.

| Class | Share | Hits out of 20 |
| --- | --- | --- |
| none | 0% | 0 |
| very_low | above 0%, below 25% | 1–4 |
| low | 25% to below 50% | 5–9 |
| moderate | 50% to below 75% | 10–14 |
| high | 75% to below 100% | 15–19 |
| all | 100% | 20 |

The other three classes retain their original meaning. no_link means no modelled walking path within budget, alternative_only flags sensitivity to network attachment, and unsnapped indicates missing attachment. Review these separately. Equal scenario weights include both Sunday and the holiday. The indicators cover sampled departures in the selected feeds and say nothing about destination suitability, realised reliability, affordability or individual hardship.

For a map caption cite ZTP Kraków GTFS, GUS NSP 2021 and © OpenStreetMap contributors (ODbL 1.0). Document the four dates, five departure times and budget. Test sensitivity to band boundaries and repeated schedules before recommending interventions.
