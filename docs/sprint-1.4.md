# Sprint 1.4 | Integrate the three Kraków schedules

## Run from the repository root

Use the active development environment with the editable package installed.

```powershell
python -m pip install -r requirements-integration.txt
python -m transport_analyzer.gtfs.integrate data/raw/gtfs/20261221T225508Z-d252decd
python -m pytest -q
```

Substitute the folder of your acquisition. Each successful build creates a new UTC timestamp directory under data/processed/<snapshot>. The command repeats the Sprint 1.3 audit and refreshes the quality report. Blocking findings stop the build. Temporary storage is needed for extracted CSV tables and the database. Leave the raw archive set unchanged.

## Keys and lineage

Raw tables use the raw_ prefix. Union by column name tolerates different column order and missing optional attributes across the three pilot feeds. The eight imported source tables are agency, routes, trips, stops, stop_times, shapes, calendar and calendar_dates. Supplementary files such as blocks.txt stay in the archives.

String UIDs combine feed and native ID. They distinguish A:12 from M:12. The integer keys in trips, routes, services and source_stops are local to the build. Never join integer keys across snapshots. Even native IDs can change between publications. The stop_times table keeps both source and physical keys, numeric sequence, times and boarding restrictions. Always order by trip_key and seq explicitly. The calendar remains unresolved until Sprint 1.5.

## Platform decisions

A code merges automatically only when every participating feed has one record and the entire group shares a nonempty name and identical numeric coordinates. Otherwise preserve separate provisional platform keys. A pending rule blocks automatic merging. A singleton stays separate. A missing code or a repeated feed cannot be merged by an override. The physical_stops count is a modelling result. Do not equate it with the number of real platforms.

review.csv lists unresolved groups. The ten initial entries in config/stop_overrides.csv prioritize offsets above 25 m. Roadworks at Kostrze are an unverified hypothesis. To approve a whole group, copy its group_hash from review.csv, set status to approved, add source_url and verification_date and either choose preferred_feed or supply both corrected_lon and corrected_lat. The hash covers source IDs, feed, name, code and numeric coordinates. A changed group with multiple feeds stays separate as stale. Review the evidence again on each new acquisition. The software checks presence of evidence fields, not whether evidence is accurate. The original source coordinates never change. Partial merges are outside this release.

## Inspect the build

Open transport.duckdb with a DuckDB client or use Python. The two stop exports are GeoParquet with WKB points in longitude and latitude (default CRS84). x_m and y_m use EPSG:2180. The six remaining exports are ordinary Parquet. The build records its input manifest, decisions and integration.json. has_calls only signals a scheduled stop occurrence. Check pickup_type, drop_off_type and service date before routing.

```sql
SELECT stop_code, stop_uid, stop_name, physical_key, stop_lon, stop_lat
FROM source_stops WHERE stop_code = '724-01' ORDER BY feed;

SELECT p.match_status, count(*) AS model_platforms
FROM physical_stops p GROUP BY 1 ORDER BY 1;
```

Source: [ZTP Kraków](https://gtfs.ztp.krakow.pl/), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Derived integration and provisional matches by Transport Analyzer.

## Verify the latest successful build

Run after the build succeeds. The verifier checks the row counts of eight exports, decodes every exported point against its coordinates and reconstructs source events inside DuckDB. Equal counts plus EXCEPT ALL protect against duplicate substitutions. It compares feed, trip and stop IDs, numeric sequence, arrival, departure, pickup and drop-off. It does not check every attribute of the Parquet exports.

```powershell
$build = Get-ChildItem "data/processed/20261221T225508Z-d252decd" -Directory -Filter "2*" | Sort-Object Name -Descending | Select-Object -First 1
python -m transport_analyzer.gtfs.verify_build $build.FullName
```
