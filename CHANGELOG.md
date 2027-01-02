# Changelog

## 0.2.0

- Add first-boarding maps for 5, 10 and 15 minutes, city comparisons and weighted Gini.
- Rank contiguous areas, inspect nearby OSM places and export cluster data as CSV.
- Validate the Equity payload and all pilot travel-time maps before deployment.

## 0.1.0

- Explore scheduled accessibility from three pilot origins across four service dates.
- Compare walking, transit and combined travel on a 125 m grid.
- Inspect five-minute departure profiles, coverage changes and point travel times.
- Assemble OSM multipolygons with inner rings. Use thinner fallback river lines,
  offset origin labels and a collapsible legend.
- Prepare compressed static assets locally and verify them before manual Pages deployment.

The pilot covers three origins and four specific dates. The browser uses
precomputed travel times. Real-time disruptions and arbitrary origins are
outside the scope of this version.
