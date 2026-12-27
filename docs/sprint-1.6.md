# Sprint 1.6 | Scheduled connections

From the repository root with the editable package installed, choose a snapshot with a completed Sprint 1.4 build. The Sprint 1.5 calendar module is required. Previous CSV exports are unnecessary.

```powershell
python -m pip install -r requirements-connections.txt
$snapshot = "20261221T225508Z-d252decd"
python -m transport_analyzer.gtfs.connections $snapshot 2026-12-22 --start 00:00:00 --minutes 120 --templates
```

By default the command reads the latest completed integration in that snapshot. Pass --build with its directory name for reproducibility. Use the final Saved path. The earlier calendar log points to temporary staging. Each successful execution creates an independent directory in data/reports/<snapshot>/connections/<build>/.

## From calls to legs

DuckDB pairs rows with LEAD partitioned by trip_key in numeric sequence order. Gaps in sequence numbers are legal. Each departure uses the next arrival, preserving dwell time at intermediate stops. Pickup comes from the origin and drop-off from the destination. Blank flags default to zero. Retain all other flags including conditional and restricted calls because riders may stay aboard.

- templates.parquet (optional) contains legs for all templates before service selection. Keys are trip_key and seq.
- daily.parquet contains the requested service date including late trips beyond 24:00.
- window.parquet contains dated legs departing in [start, end). Arrival may exceed end. Enforce any arrival deadline during routing. Source stop keys and physical stop keys remain separate.
- window.npy is a packed structured array in departure order. Five signed 32-bit integers store dep_s, arr_s, from_stop, to_stop and instance_index. Two unsigned bytes store pickup and dropoff. Stop keys are one-based. The zero-based window instance index identifies a dated trip only within this export. Join via the matching window.parquet, never via another window or daily.parquet.
- by_feed.csv summarizes departures by feed and service date using Polars. regular_pickups counts only pickup=0.
- calendar/ stores Sprint 1.5 outputs. summary.json includes coverage flags, counts and local runtime. Inherit the nominal 86400-second day limitation. Avoid DST transition analysis.

## Reference observations

| Date | Start | Minutes | Overlapping trips | Trips with departures | Legs |
| --- | --- | ---: | ---: | ---: | ---: |
| 2026-12-21 | 23:30 | 120 | 247 | 242 | 3781 |
| 2026-12-22 | 00:00 | 120 | 104 | 103 | 2026 |
| 2026-12-22 | 07:30 | 120 | 2566 | 2554 | 43703 |
| 2026-12-25 | 00:00 | 120 | 101 | 98 | 2199 |
| 2026-12-25 | 07:30 | 120 | 1214 | 1207 | 20554 |

The last leg of A:20261221_1_131213812_23 on line 245 runs from Góra Borkowska at 23:59 to Borek Fałęcki at 24:01. At midnight it is underway and cannot be boarded for that leg.

Inspect the array without loading the complete file into memory. Run inside the final output directory.

```python
import numpy as np

legs = np.load("window.npy", mmap_mode="r", allow_pickle=False)
print(legs.dtype.names, legs.shape, legs[:5])
print(np.searchsorted(legs["dep_s"], 1800, side="left"))
```

For the midnight window the last expression gives the first index at or after 00:30. It can equal the array length. The counts measure scheduled inter-stop movements, not passengers or reachable destinations.

Source: [ZTP Kraków](https://gtfs.ztp.krakow.pl/), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Derived connections by Transport Analyzer.
