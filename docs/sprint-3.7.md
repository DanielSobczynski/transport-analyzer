# Sprint 3.7 — Departure-time profiles

Run from the project root using a single Sprint 1.6 window and matching 2.7 build.

```powershell
python -m transport_analyzer.routing.profile --window "$window" --access "$access" --point 15822 --target 33889 --starts 07:30:00 07:38:28 07:38:29 07:45:00 08:00:00 08:30:00 --minutes 60
```

Use --xy 564138.702 241396.874 instead of --point to select the closest
populated demand centroid within 150 m in EPSG:2180. Report the displacement.
The query starts at the centroid. No additional walking from the given coordinates
is included. Use point_idx for an exact demand or POI origin in the selected build.

Every start uses the same duration, entirely within the input window.
The configured maximum and thresholds apply. The window end is exclusive for
departures and inclusive for arrivals. The default horizon is 60 minutes.
Each scenario reruns the one-to-all model separately. This is a sampled profile,
not a search for the best departure over a continuous interval.

## Output

Each data/reports/routing/profiles UTC directory contains a summary and one
HHMMSS subdirectory per start, compatible with routing.journey --scenario.
Each subdirectory retains the point layers and initial stop list.

- comparison.csv covers all configured thresholds up to the horizon. Extra
  residents and POI are the combined counts minus walking-only counts.
- categories.csv counts POI by category across the analytical extent. Transport
  stops remain separate categories. Walk and transit can overlap. Best counts
  each point once and additional measures the gain over walking.
- target.csv is written when --target is specified. Times are elapsed seconds.
  Blank values mean unavailable within the common horizon. Arrival is the best
  clock time, including the direct walk option.

For the Pychowice test, 92 seconds of access reaches the 07:40 bus exactly
from 07:38:28. One second later the original boarding is infeasible. Other
paths can still be available. The model assumes on-time service and accepts
boarding at equality. Do not interpret the threshold as a recommended departure.
