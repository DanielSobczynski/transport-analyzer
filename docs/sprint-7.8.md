# Sprint 7.8 — Equity workspace

Apply equity-7.8.patch once at the repository root. Start from the compact
Pages directory built in Sprint 6. Keep the screening and robustness reports
under the same reports parent. Run the following command in PowerShell.

    python -m transport_analyzer.accessibility.equity_site --robustness "$robustness" --pages pages

Serve the generated directory over HTTP. The build leaves pages untouched.
The preview reuses existing geometry, travel times and basemap. Its optional
manifest entry points to a gzip payload requested on first Equity activation.
The standard Sprint 6 builder alone omits this entry. Deployment is separate.

## Interpretation

The study area, city and remaining area use the same equally weighted departure
sample. Mean is a percentage of all resident-scenarios with eligible first
boarding within the walking plus waiting budget. Gini is population-weighted
among baseline walkable cells including zero successes. Undefined values
display as a dash. The map uses the original nine classes. Selecting a ranking
changes the list and CSV while retaining the other classes for context.

Rook clusters include populated cells only. Schedule means fewer than half of
sampled starts. No link means no modelled pedestrian link within the budget.
The list displays the largest 15 in the study area, including cross-boundary
clusters. Select a row to fit and outline the cells. Click a cell for its
sample and cluster identifier. CSV includes all clusters of the selected type.
Mean, strict and edge are percentages. Queen is the population of the enclosing
component under corner-inclusive adjacency. Never sum this column across rows.

## Acceptance checks for the December pilot

At 15 minutes expect 1,210 schedule clusters (160,551 residents) and 1,587
no-link clusters (116,352). Check switching budgets, clicking cells, CSV,
Method and returning to Explore. The leading no-link cluster contains 9,258
residents. Inspect coverage of other operators before interpreting it.
