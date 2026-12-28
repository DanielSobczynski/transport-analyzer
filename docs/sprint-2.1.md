# Sprint 2.1 | Spatial inputs from GeoRoute Intelligence

Use the GeoPackages produced by the [GeoRoute ETL](https://github.com/DanielSobczynski/georoute-intelligence/tree/main/backend/etl) on the same machine. The public repository contains the ETL code. Local outputs are required. No database or credentials are needed.

Run from the Transport Analyzer project root with the development environment active.

```powershell
python -m pip install -r requirements-spatial.txt
python -m transport_analyzer.spatial.georoute --check-only
python -m transport_analyzer.spatial.georoute
python -m transport_analyzer.settings --require-files
```

Discovery looks for a single complete data/processed folder one or two directories below the project parent or grandparent. For another location or multiple matches, append --source followed by the quoted GeoRoute project path or its data/processed directory to each import command. The source must contain study_area.gpkg, analytical_extent.gpkg, population_grid.gpkg and poi.gpkg. If supplied, demand_points.gpkg must agree with the grid after sorting by grid_id. A mismatch fails the run. Without the point file, centroids are derived in EPSG:3035.

The check-only option exercises the export in temporary storage. A normal run writes data/raw/georoute only when absent or empty. Keep the existing Sprint 0.2 paths. Archive existing inputs before replacing them. Do not mix source vintages. Keep the generated files out of Git.

## Model decisions

The 2021 grid is checked in EPSG:3035 against a 15625 square metre reference (1 square metre tolerance). Centroids are checked within 10 cm. Membership is boundary-inclusive and uses the centroid. A cell can extend outside the reporting area. Population is assigned in full and never area-weighted. Points used for driving-network snapping are excluded from the choice of pedestrian nodes. The original population grid and POI locations are retained, including previously unmatched observations. No pedestrian routing is performed here.

The city and the 10 km analytical extent are exported as separate GeoPackages. GeoParquet outputs contain population polygons, demand points and POI in EPSG:2180. The in_city flag distinguishes Kraków from the larger study extent. The 10 km extent is an analytical boundary, not a statutory metropolitan area or a limit on ZTP routing.

Inspect summary.json for input SHA-256 digests, counts, areas, source of centroids and differences from the GeoRoute baseline. Differences are observed minus expected and do not block import. Investigate discrepancies before comparing scenarios. Review poi_categories.csv for coverage. A matching baseline does not imply that every POI is current. The input baseline is 33657 cells, 1162391 residents, 800873 city residents and 11073 POI.
