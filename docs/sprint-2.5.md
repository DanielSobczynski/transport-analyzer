# Sprint 2.5 — Stop reconciliation

Run from the repository root with a completed snapping directory.

```powershell
python -m transport_analyzer.network.reconcile --snap "$snap"
```

The command follows the stored build identifiers to the original GTFS integration
and topology. Keep these directories together. It checks group fingerprints
against review.csv and reads the override file frozen at integration time.

## Evidence

Compare every unordered pair within each unresolved group. Record the direct
EPSG:2180 offset and both directed walking distances. Each walking estimate adds
two straight connectors to the shortest directed path between their graph nodes.
The CSR holds seconds. Convert to metres using the same uniform speed as snapping.
The inclusive transfer walking budget defaults to 500 m. No boarding penalty applies
to this diagnostic. A blank distance means a missing attachment, disconnected
components or no path found within the budget in that direction. A bounded search
cannot distinguish an unreachable destination from one beyond the limit.

## Outputs under data/processed/reconciliation

- groups.csv contains one row per code, sorted by maximum offset. Import stop_code as text.
- pairs.csv links source stop UIDs a and b. ab_m runs from a to b, ba_m in reverse.
- review_points.parquet keeps provisional keys and original stop positions projected
  to EPSG:2180. Filter by queue in QGIS and overlay pedestrian edges and review lines.
- summary.json counts groups, records, unordered pairs, queues and relations. Flags overlap.

Priority groups have an existing rule, stale decision, conflicting name, repeated
feed, offset above 25 m, a connector review flag or a problematic network comparison.
Among remaining groups, same_node_candidate requires every pair to share a snapped
node. Inspect covers the remaining groups. A common vertex can serve distinct platforms.

## Decision procedure

Preserve provisional keys unless independent evidence confirms a whole group.
Check platform location, direction, service dates and operator notices. Record the
source URL, verification date, group_hash and preferred feed or verified coordinates
in config/stop_overrides.csv using the Sprint 1.4 schema. Keep uncertain entries pending.
Rebuild integration and dependent connection, topology and snapping outputs after
any approved change. Never mix old timetable keys with new platform keys.
This audit writes no automatic merges and creates no transfer edges.
