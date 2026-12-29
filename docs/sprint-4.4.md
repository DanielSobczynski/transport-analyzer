# Sprint 4.4 — POI accessibility by category

Run in the repository root with a timestamped Sprint 4.1 grid output. The command
reads the poi layer from accessibility.gpkg, summary.json and coverage.csv.
It uses point travel times directly. No polygon intersection or routing run is needed.

```powershell
python -m transport_analyzer.accessibility.poi --grid "$grid" --k 5
```

## Interpretation

Outputs under data/reports/accessibility/poi use three destination scopes.
City and outside_city partition the full extent. Each mode is evaluated separately.
Walk_only is direct walking, via_transit requires a ride, and combined selects the
faster feasible time per POI. The modes overlap.

- inventory.csv lists normalized categories with city and total supply. Review this first.
  Edit config/poi_groups.toml and rerun if local category names differ. Matching uses
  case folding and treats hyphens and whitespace as underscores. Each category belongs
  to at most one group. Transport and unmapped records remain visible but are excluded
  from service counts. The initial mapping is provisional.
- categories.csv reports cumulative counts and percent of the category's supply at
  inclusive 15, 30, 45 and 60 minute budgets. Missing times stay in the denominator.
- nearest.csv reports rank 1 and rank k per category across the full routing horizon.
  The kth arrival is the first time at which k individual destinations are reachable
  from the origin. It does not describe visiting k places in sequence. Equal times
  are ordered by point_idx. Use point_idx with the matching journey scenario.
  Insufficient_supply means fewer than k records in the area. Not_reached means
  sufficient records but too few finite times. Categories absent in an area have no row.
- diversity.csv counts distinct recognized service categories and functional groups.
  The denominator is the number present in the selected area. All POI counts are
  reconciled to coverage.csv before publication.
- summary.json stores the grid metadata, k, classification and unmatched categories.

A POI is one source record. This metric does not model opening hours, capacity,
quality, duplicate facilities under different IDs or service demand. Compare multiple
origins using the same classification and schedule. A single departure cannot
establish citywide 15-minute accessibility.
