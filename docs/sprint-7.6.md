# Sprint 7.6 — Contiguous gaps in first-boarding access

Run `python -m transport_analyzer.accessibility.clusters --screening PATH` on a
7.5 report directory. Outputs go to a new UTC directory under data/reports/clusters.

For each budget (5, 10, 15 minutes), build two induced undirected graphs on
populated 125 m cells. The schedule graph includes baseline walkable cells
with strictly fewer than half of sampled starts allowing boarding within the
combined walking and waiting budget. The no_link graph includes cells with
no modelled pedestrian link within budget. Alternative-only and unmatched
cells remain outside both graphs. Zero-population cells cannot bridge gaps.

The spatial index filters candidate pairs. Shared boundary segments form edges
(rook adjacency). Corner contacts are excluded. SciPy finds connected components.
Single cells are retained. City limits do not split components. Population splits
use the original centroid assignment. The anchor is the lowest point_idx in each
component. Compare identifiers only within the same screening build.

## Outputs

- totals.csv includes empty groups and city/outside totals.
- ranking.csv and clusters.gpkg (clusters, EPSG:2180) are written when any
  component exists. Filter on minutes before mapping. km2 is nominal grid area.
- rank_pop orders by residents within budget and kind. For schedule, missed_mean
  is the mean number of residents unable to board across equally weighted starts,
  sum(population * (N - hits)) / N. mean_pct is the population-weighted success
  percentage. rank_gap orders by descending missed_mean. Ties use population
  then anchor. Schedule metrics are empty for no_link.
- summary.json retains input metadata and records the adjacency and selection rules.

These descriptive clusters depend on sample times, grid resolution, pedestrian
attachments, study boundaries and included GTFS services. Inspect edge clusters
and check local operators before drawing conclusions. A successful boarding
can be in any direction. The metric does not establish access to a useful
destination, observed ridership or transport poverty.
