# Sprint 6 — Transport Analyzer Web GIS

## Build and preview

Run in the repository root with the Python environment used for Sprint 5.8.
Keep the dense report and its original temporal pilot together. No new scan is needed.

```powershell
$dense = (Get-ChildItem data\reports\dense -Directory -Filter '2*' | Sort-Object Name -Descending | Select-Object -First 1).FullName
$meta = Get-Content "$dense\summary.json" -Raw | ConvertFrom-Json
$temporal = Join-Path data\reports\temporal $meta.pilot
python -m transport_analyzer.accessibility.site --temporal "$temporal" --dense "$dense"
if ($LASTEXITCODE -ne 0) { throw "Site build failed" }
$site = (Get-ChildItem data\reports\site -Directory -Filter '2*' | Sort-Object Name -Descending | Select-Object -First 1).FullName
python -m http.server 8002 --bind 127.0.0.1 --directory "$site"
```

Open http://127.0.0.1:8002/ in a WebGL 2 browser. Use HTTP so that modules
and binary fetches work. MapLibre GL JS 5.24.2 and its license are bundled.
The optional street layer uses six road classes from the matching pedestrian
graph, merges reverse copies and simplifies lines at 6 m in EPSG:2180.
It is visual context only. No external tile service is used.

## Interpretation and checks

The pilot contains three origins, four dates and five map departures.
Each map stores walk and transit seconds per destination. Combined travel takes
their minimum. The missing value 65535 means no result in the search horizon.
The map uses cumulative 15, 30, 45 or 60 minute thresholds and a fixed 60 minute
search. The gain view compares combined travel with direct walking. Orange cells
have no measured walking time within the horizon. Change compares the selected
date with a reference date at the same origin, departure, budget and mode.
POI dots show reachable points on the selected date, including transport stops.

The dense chart uses combined travel only. Its 193 samples span 06:00–22:00.
The slider reads the profile independently of the five mapped departures.
The next-step delta is the following value minus the current one. The chart
rescales to the larger peak of the two series. A single date cannot establish
a typical day or identify the cause of an abrupt change.

The builder checks report lineage, asset sizes and SHA-256 digests, requires
complete series and compares all four measures at each pilot checkpoint.
The browser recomputes 12 metric rows per loaded scenario. CSV exports the
selected and reference dates for all four budgets in the selected mode and area.

For snapshot 20261221T225508Z-d252decd, select Tyniec, holiday, 07:30, 60 min,
combined, study area. Expect 14,248 residents and 152 POIs. The weekday reference
has 256,416 residents and 2,389 POIs. Move the chart to 07:25 to see 428,309
residents and a five-minute change of −414,061. Select Kraków to check that
the holiday 07:30 count changes to 12,696.

## Inspect a journey locally

Click a destination for its point and origin indices. Detailed itineraries
require the original routing inputs. Use the same date, departure and origin
as the map. This example uses Pychowice. Set $window and $scenario to the
directories printed after Saved by the preceding command.

```powershell
python -m transport_analyzer.gtfs.connections $meta.snapshot 2026-12-25 --start 07:30:00 --minutes 60 --build $meta.gtfs_build
$window = Read-Host "Saved connections directory"
python -m transport_analyzer.routing.multimodal --window "$window" --access "data/processed/access/$($meta.access_build)" --point 15822 --policy $meta.policy
$scenario = Read-Host "Saved multimodal directory"
python -m transport_analyzer.routing.journey --scenario "$scenario" --target 33889
```

## Static release

Review distribution rights for the population grid, POIs and derived layers
before publishing. Stage only the contents of the generated site directory,
including .nojekyll, in the root of a dedicated Pages branch. Keep raw feeds,
routing intermediates and other reports private. Configure Pages to serve that
branch root. After deployment repeat the checks above at the project URL.
The build command neither pushes commits nor changes repository settings.
