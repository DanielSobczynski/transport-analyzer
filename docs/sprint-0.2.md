# Sprint 0.2 | Study area and routing assumptions

Run from the project root with the Sprint 0.1 environment active.

```powershell
python -m transport_analyzer.settings
python -m pytest -q
python -m ruff check .
python -m ruff format --check .
```

The check reads both TOML files on every invocation. Use --require-files before GIS ingestion to fail on missing inputs. Presence alone says nothing about CRS, topology, attributes or provenance.

## Geographic scope

Report Kraków city and the broader GeoRoute study area separately. The second boundary represents the previous analytical extent, not an official metropolitan definition. Input filenames are proposed local export targets. Keep the four files outside Git. Before computing indicators, check each layer's actual CRS, validity, area, unique keys, population vintage and totals. Import original cells and POIs without car network snapping.

Use EPSG:2180 for planar distances in metres. Export longitude and latitude in EPSG:4326 for GeoJSON. Assign population by cell centroid and POIs by point using boundary-inclusive coverage. Count each identifier once per reporting area. Report missing access separately from unreachable destinations. Do not truncate a journey when it crosses a reporting boundary. Retain all ZTP connections and assess pedestrian network edge effects.

## Default model

The initial speed is a modelling assumption. Walking seconds equal the ceiling of metres times 3.6 divided by km/h. Access and egress each allow 1200 m along the pedestrian network. Direct walking is a separate alternative bounded by journey duration. Report cumulative reach at 15, 30, 45 and 60 minutes from departure, with a 120-minute search horizon.

For an ordinary change of vehicle with no explicit GTFS rule, reject walking distances above 500 m. The earliest boarding offset is the greater of walking time and the 120-second minimum. At 240 m the passenger walks for 180 seconds and may board at that point. Count the walk once and classify the remaining interval to departure as waiting. Staying on the same trip bypasses this rule. Apply explicit GTFS restrictions and minima in the future router. The current helper only models the fallback.

## Experiment

Change walking_speed_kmh to 4.0, run the checker and compare the time needed to cover 1200 m with the baseline. Restore 4.8. The limit changes from 900 to 1080 seconds, so the former 15-minute walking catchment is no longer attainable at its outer edge.

## MVP acceptance criteria

| ID | Requirement | Evidence to collect |
| --- | --- | --- |
| FR-01–02 | Download, validate and integrate three feeds | Snapshot manifest and key audit |
| FR-03 | Select service date and departure | Calendar exception and overnight tests |
| FR-04 | Route pedestrians | Check crossings and disconnected stops |
| FR-05–07 | Earliest arrival, transfers and itinerary | Compare against a time-expanded reference and reconcile leg times |
| FR-08–10 | Cumulative population and POI accessibility | Unique IDs, monotone totals and coverage report |
| FR-11 | Compare scenarios | Same origin and inputs except selected time or date |
| FR-12–13 | Map and export | Match CSV and GeoJSON totals to Python |
| FR-14–15 | Publish demo with methodology | Check public URL, source versions and attribution |
