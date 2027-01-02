# Sprint 7.7 — Sensitivity of first-boarding clusters

Run from the repository root with the standard sibling screening and clusters
directories under data/reports. The CLI resolves the screening build recorded
by Sprint 7.6. Use the same analysis boundary as Sprint 7.4.

    python -m transport_analyzer.accessibility.robustness --clusters PATH

For each budget, select populated cells with baseline walking access and
success in strictly less than 25%, 50% or 75% of sampled departures.
For 20 starts these are 0–4, 0–9 and 0–14 successes. Keep no_link separate.
Exclude alternative-only and unmatched cells. Each mask is evaluated with
rook (shared edge) and queen (edge or corner) adjacency. Queen may merge
components while preserving population. A corner does not imply a walkable path.

## Outputs

- sensitivity.csv includes 24 runs. largest and top10 are population counts.
  The threshold is empty for no_link. Compare adjacency within a fixed mask.
- audit.csv and audit.gpkg (audit layer) use the original 7.6 geometries.
  Each row represents one baseline component. queen_rank and queen_residents
  refer to its enclosing queen component. Several rows may share a parent.
  Never sum queen_residents across rows. rook_share_pct is the percentage of
  that parent's population contributed by this row.
- strict_pct is the population percentage within a baseline schedule cluster
  still selected below 25%. Those cells may fragment. It is undefined for no_link.
- edge_pct is the population percentage whose grid centroids lie within
  speed times budget of the study boundary (400/800/1200 m at 4.8 km/h).
  This flags exposure for review across both city and outside cells.
  It cannot identify missing services or establish boundary bias.
- summary.json records provenance. Empty selections retain sensitivity and summary.

The audit checks baseline totals and component identifiers, counts, anchors
and population ranks before publishing. The same equally weighted departure
sample is used throughout. Testing calendar weights or removing a service day
requires per-scenario cell outcomes beyond the aggregated hit counts.
