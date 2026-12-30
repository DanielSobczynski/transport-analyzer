# Sprint 6.11 — Map context and temporal analytics

Apply this incremental update to Sprint 6. Use the same environment, pilot,
dense run and regional OSM extract as before. From the repository root run

```powershell
python -m transport_analyzer.accessibility.site --temporal "$temporal" --dense "$dense" --pbf "$osm"
if ($LASTEXITCODE -ne 0) { throw "Site build failed" }
$site = (Get-ChildItem data\reports\site -Directory -Filter '2*' | Sort-Object Name -Descending | Select-Object -First 1).FullName
python -m http.server 8003 --bind 127.0.0.1 --directory "$site"
```

Open http://127.0.0.1:8003/ with WebGL 2 enabled. Each build creates a new
directory. The previous report stays intact. The optional PBF requires the
existing requirements-walk.txt dependencies. Omit --pbf to skip geography.

## Reading the interface

- Explore sets the origin, service day, map departure, mode and travel budget.
  Coverage divides the count by the total for the selected destination area,
  including unreachable points. POIs include transport stops.
- Compare switches to change mapping. Swap days reverses the reference.
  The table reports selected minus reference residents at all four budgets.
  A zero baseline leaves percentage change undefined.
- Analytics compares combined travel across 193 departures per date. The dark
  mark tracks map time. Orange tracks the independent profile cursor. The
  next-step change uses the following five-minute sample minus the current one.
  The green and red markers identify the first maximum and minimum. The
  optional centred three-sample mean keeps the first and last values unchanged.
  Markers, tooltip, statistics and deltas always use raw observations.
  CV is 100 times sample standard deviation divided by the mean.
  Expand opens a larger chart. Escape returns to the sidebar.

## Cartography

Geographic adds place nodes, selected roads, rivers, canals, streams and
simple closed green or water ways. Relations, complex shorelines and missing
references can leave gaps. River widths are illustrative. Labels are culled by
zoom and screen space. Local streets uses the earlier walking graph overlay
when available. Minimal hides both. The boundary and analysis remain visible.
The clipped context uses the cell bounding rectangle plus 0.015 degrees.
The manifest records the optional PBF SHA-256 separately. No routing input is
changed or recalculated. Review redistribution rights before publication.

## Regression example

For the December pilot, select Pychowice, weekday, 12:00, 45 minutes, combined
travel, study area, Saturday reference. Expect 429,418 residents (36.94%)
and 3,807 POIs (34.38%). Reference counts should be 99,434 and 931.
At 12:10 the raw resident profile should show 240,262 versus 236,348.
Moving the cursor and smoothing must leave the noon map unchanged.
