# Sprint 1.2 | Schedule exploration

Install with `python -m pip install -r requirements-eda.txt` in the editable project environment. Open notebooks/01_gtfs_exploration.ipynb in VS Code with the Jupyter extension. Select the same Python environment. Run all cells. For reproducibility set snapshot_id to the folder name in the first cell. By default the newest snapshot is selected. Integrity verification checks local bytes against the local manifest. The reference comparison checks those digests against the archive set used here.

## Baseline findings · 21 December 2026

| Service date | A | M | T | Total |
| --- | ---: | ---: | ---: | ---: |
| 21 December | 10280 | 2590 | 3690 | 16560 |
| 25 December | 5943 | 1765 | 2104 | 9812 |

The reduction of 6748 scheduled trips (40.75%) does not measure passenger losses or a proportional change in accessibility. Compare identical departure windows and origins in a later sprint.

Of 3467 nonblank stop codes, 619 appear in multiple feeds. All shared codes agree on name, while 196 differ in coordinates. Quantify distances before merging. No stop ID spans feeds here. Keep composite keys across future snapshots.

Across the full archive, 483 trip records cross midnight and 1206 start at hour 24 or later. These are counts of trip templates across calendars. Line 601 has a 64-call trip. Line 214 has eight ordered stop patterns across both directions and 22 geometry IDs. Preserve the differences between routes, patterns and shapes.

Source: [ZTP Kraków](https://gtfs.ztp.krakow.pl/), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Derived summary by Transport Analyzer.
