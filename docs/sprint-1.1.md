# Sprint 1.1 | Schedule acquisition

From the repository root run `python -m transport_analyzer.gtfs.acquire`.
Python 3.11+ and the existing config/sources.toml are sufficient.
The downloader uses the standard library. Run tests offline with `python -m pytest -q`.

Each run creates a new directory in data/raw/gtfs using the UTC start time and a random suffix. An identical download still has a separate acquisition record. Compare SHA-256 values to detect unchanged archives. All three downloads share a run, but their publication times may differ. Never infer service validity from retrieval time.

Inspect manifest.json for source, license, retrieval times, HTTP metadata, sizes, SHA-256, archive members, publisher versions and calendar diagnostics. Run `python -m transport_analyzer.gtfs.acquire --verify data/raw/gtfs/ID` with the actual directory name to check stored bytes against the local manifest offline. Keep the entire folder together. Git ignores data/.

The loader retries network errors, streams to staging, checks ZIP integrity, requires core filenames and checks for potential service. Only a complete set becomes visible as a snapshot. These checks do not establish timetable accuracy or referential integrity.

## Baseline observed on 21 December 2026

| Feed | Version | Routes | Stop rows | Trip rows | Stop time data lines | Added service dates |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| A | 20261216_20261221 | 161 | 2978 | 85888 | 1831186 | 412 |
| M | 1722_1723 | 33 | 765 | 22660 | 448272 | 409 |
| T | 20261221 | 23 | 360 | 15573 | 454386 | 91 |

Counts cover all services. Stop rows can represent the same physical stop across feeds. Stop time lines exclude the header. Each calendar row has seven zero flags. For a selected date, start with weekly services valid on that date, add exception type 1, remove type 2, then join trips on (feed, service_id). Added service dates count rows, not trips. Check previous service days for trips after midnight. No transfers.txt is present in this snapshot.

Source: [ZTP Kraków](https://gtfs.ztp.krakow.pl/), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Original ZIPs unchanged. Counts and metadata derived by Transport Analyzer.
