# Sprint 4.7 — Static web data contract

Run from the repository root. Supply one or more complete Sprint 4.1 grid folders
in the desired display order. Each run replaces the active catalogue. Include
every scenario to retain. The exporter never chooses the latest result implicitly.

```powershell
python -m transport_analyzer.accessibility.export --grid "$grid"
python -m http.server 8000 --bind 127.0.0.1 --directory web
```

Open http://127.0.0.1:8000/preview.html in a modern browser. For two grids pass
`--grid "$gridA" "$gridB"`. Optionally run `node web/verify.mjs` to validate all
scenarios without a browser. Node is optional for export and preview.

## Schema 1

The entry point is web/data/manifest.json. All asset paths are relative to that file.
The manifest is replaced last, after checks pass. Files are content-addressed with
a SHA-256 prefix. Older unreferenced assets remain on disk. Publish only listed
assets and the matching manifest. Generated data stays ignored by Git. Check
source permissions and attribution before any public release.

- Shared GeoJSON layers use WGS84 longitude then latitude rounded to six decimals.
  Cells carry population and in_city. POIs carry category and in_city. The city
  boundary is a separate overlay. Cells and POIs expose numeric feature IDs equal
  to global point_idx. Keep those IDs when applying MapLibre feature state.
  Avoid automatic ID generation. City boundary IDs are local to that source.
- A scenario contains the grid folder name, service date, local service-day times,
  origin index and coordinates, coverage statistics and a binary asset reference.
  Source paths are omitted. Each four-byte record holds unsigned little-endian
  walking and transit seconds, respectively at offsets 4*i and 4*i+2.
  The value 65535 means unreachable in the scenario window. Zero is valid.
  Take the minimum for combined duration. Only subtract finite durations for
  savings. Prefer walking on ties. The horizon must be below 65535 seconds.
- All scenarios share a GTFS snapshot, access build and matching static features.
  Verify boarding policy and transfer limits before comparing grid outputs because
  the Sprint 4.1 metadata does not include these options.
- Python verifies 12 combinations of modes and thresholds after encoding.
  JavaScript verifies the counts independently from decoded times and GeoJSON.
  The preview checks the selected scenario and the Node script checks all of them.

## Scope

The canvas preview uses a local equirectangular approximation for visual checks.
It shows the selected mode and budget. Pale cells are outside the current budget
or unreachable, orange marks the origin and optional dark points show reachable
POIs. Threshold metrics count all POIs including transport. The preview does not
perform routing or validate the underlying network. Full spatial diagnostics
remain in Sprint 4.6. Source attribution must accompany any published data.
