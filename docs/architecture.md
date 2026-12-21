# Architecture and release gates

The pilot covers Kraków and surrounding municipalities served by the three ZTP feeds.
Report city results separately from metropolitan results. Measure pedestrian and
population coverage before drawing conclusions about underserved areas.

| Sprint | Output | Acceptance check |
| --- | --- | --- |
| 0 | Installable Python project | Tests and CLI run from a clean checkout |
| 1 | ZTP feed inventory and dated connection table | Compare active trips against raw files for one date and an exception day |
| 2 | OSM walking graph and transfer links | Inspect barrier crossings and report unmatched stops |
| 3 | Earliest arrival CSA in Python | Match a small time-expanded reference graph including missed transfers |
| 4 | Reachable residents and POIs | Each cell or POI counted once per threshold, cumulative totals never decrease |
| 5 | Time comparisons | Compare actual service dates with a fixed origin and walking parameters |
| 6 | MapLibre demonstration on GitHub Pages | Verify displayed totals against Python output and test CSV and GeoJSON export |

## Data flow

1. Archive the three original ZIPs by snapshot under data/raw. Record retrieval time,
   URL, checksum and service coverage. Never mix silent updates across snapshots.
2. Use Polars and DuckDB to normalize identifiers and calendar exceptions. Keep source
   identifiers as strings. Namespace keys by feed before reconciling physical stops.
3. Sort each trip by numeric stop sequence. Each consecutive pair contributes a
   connection with departure stop, arrival stop, departure seconds, arrival seconds
   and trip key. Sort the resulting connections by departure. Store spatial inputs
   as GeoParquet. Use TOML for the initial source registry to avoid an extra dependency.
4. Calculate walking costs on the pedestrian network, including access and egress.
   Keep the earliest arrival and the time ready to board separate. Staying on the
   same trip does not require transfer slack. Include direct walking.
5. Calculate cumulative accessibility at 15, 30, 45 and 60 minutes from cell
   and POI travel times. Report missing coverage separately from unreachable destinations.
6. Publish selected scenarios first. Enable browser routing after its outputs match
   Python and network size and latency have been measured.

## Sprint 1 starting point

Read config/sources.toml with tomllib. Inspect actual ZIP members before designing
the importer. For each feed, record filenames, column names, row counts, service
date ranges, duplicate identifiers and missing references. Select dates from the
intersection of coverage and label holiday service separately.
