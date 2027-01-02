# Transport Analyzer

**Public transport accessibility in Kraków and its metropolitan area**

How many people and points of interest can you reach in 45 minutes if you
leave home at 07:30? Transport Analyzer combines scheduled bus and tram trips
with walking, waiting and transfers. A static MapLibre dashboard lets you
compare service dates and inspect the results on a 125 m population grid.

[Open the live map](https://danielsobczynski.github.io/transport-analyzer/) · [Method and assumptions](docs/sprint-6.11.md) · [Changelog](CHANGELOG.md)

[![Tyniec on 25 December at 07:30, showing 14,248 residents within 60 minutes](docs/images/tyniec-rc1.webp)](https://danielsobczynski.github.io/transport-analyzer/)

*Public pilot, RC1. Tyniec, 25 December 2026, 07:30 local time. Each coloured cell represents a populated grid location within the selected budget.*

## Who can board within 15 minutes?

Open **Equity** to inspect all 33,657 populated cells across 20 scheduled
starts. On average, 93.78% of residents in Kraków could board within
15 minutes, compared with 29.50% in the rest of the study area.
The budget combines walking and waiting for any eligible departure.
The indicators describe a fixed timetable sample and depend on feed coverage.

[Equity methods, validation and release instructions](docs/sprint-7.9.md)

## What changes in five minutes?

For a 60-minute journey from Tyniec on 25 December, the 07:25 departure
reaches grid cells containing 428,309 residents. At 07:30 that number falls to
14,248. The difference of 414,061 shows why a single departure can give a
misleading picture of all-day access. In **Analytics**, move the cursor
between those times to inspect the change. The map stays at the selected
pilot departure.

## A trip from Pychowice

Starting near stop 508-01 at 07:30 on 25 December 2026, the model puts
215,698 residents and 2,078 POIs within 45 minutes. Compared with 22 December
at the same time, that is a drop of 24.2% and 20.4% respectively.

| Scheduled departure | Residents within reach | POIs within reach |
| --- | ---: | ---: |
| 22 Dec 2026 · 07:30 | 284,655 | 2,611 |
| 25 Dec 2026 · 07:30 | 215,698 | 2,078 |

These counts describe reachable destinations across the study area.
They do not measure passenger numbers. Each date represents one timetable.
POIs include transport stops. The model omits live delays and opening hours.

## Explore the pilot

- **Explore** selects Pychowice, Stary Kleparz or Tyniec, a date, one of five
  departures and a 15, 30, 45 or 60 minute budget. Click a cell to inspect times.
- **Compare** shows destinations gained or lost relative to a reference date.
  Export the summary for both dates as CSV.
- **Analytics** plots combined walking and transit accessibility every five
  minutes from 06:00 to 22:00. The profile cursor moves independently of the map.

The [pilot configuration](config/temporal.toml) defines 60 precomputed maps.
The browser reads shared geometry and binary travel times. It checks aggregate
counts against the selected scenarios. Routing runs offline in Python.

## How the model works

1. **Timetable.** DuckDB resolves service dates across three ZTP feeds and
   converts consecutive stop calls into departure-ordered connections.
2. **Walking.** A directed OpenStreetMap network connects stops, populated
   cells and POIs. The pilot uses 4.8 km/h, up to 1,200 m for each access
   and egress leg, up to 500 m between stops and a 120-second transfer minimum.
3. **Routing.** A Connection Scan Algorithm tracks reachable trips and
   earliest arrivals. Combined travel takes the faster result at each
   destination across direct walking and scheduled public transport.
4. **Coverage.** A destination counts once if its travel time fits the budget.
   The study area contains 33,657 populated cells, 1,162,391 residents and
   11,073 POIs. The Kraków filter restricts the destination totals to the city.

## Development setup

Run from the repository root in PowerShell with Python 3.12.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]" -r requirements-quality.txt -r requirements-spatial.txt -r requirements-walk.txt
python -m ruff check .
python -m ruff format --check .
python -m pytest -q
```

## Build the local Web GIS

The repository contains code and tests. The original population grid, POI
database, timetable snapshots, regional OSM extract and generated reports
are separate inputs. To reproduce the historical results, use GTFS snapshot
`20261221T225508Z-d252decd` and the matching spatial builds.

1. Prepare the [GTFS feeds](docs/sprint-1.1.md) and [integrated database](docs/sprint-1.4.md).
2. Prepare the [spatial inputs](docs/sprint-2.1.md) and [walking connections](docs/sprint-2.7.md).
3. Review the [routing model](docs/sprint-3.1.md) and [accessibility grid](docs/sprint-4.1.md).
4. Generate the [temporal pilot](docs/sprint-5.md) and [five-minute profiles](docs/sprint-5.8.md).
5. Follow the [local build instructions](docs/sprint-6.md) and add
   [optional OSM context](docs/sprint-6.11.md) with `--pbf`.

The application runs over HTTP in a WebGL 2 browser. Keep the generated
site separate from the source tree. Review redistribution rights before
publishing any derived data.

## Sources and credits

- [ZTP Kraków](https://gtfs.ztp.krakow.pl/) · scheduled public transport feeds, CC BY 4.0
- [© OpenStreetMap contributors](https://www.openstreetmap.org/copyright) · walking network and map context, ODbL 1.0
- [GeoRoute Intelligence](https://github.com/DanielSobczynski/georoute-intelligence) · prepared population grid and POI database
- [MapLibre GL JS](web/app/vendor/maplibre-license.txt) · browser map rendering
