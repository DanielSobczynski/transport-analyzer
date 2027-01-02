# Equity map controls and local place labels

Apply equity-7.8.2.patch once over Sprint 7.8.1. Copy the three updated web/app
files (app.mjs, equity.mjs, equity.css) to the existing Equity preview root.
Run node tests/equity-places.mjs and node tests/equity-perimeter.mjs.

Each cell votes with its population for the nearest OSM place node within
approximately 2 km. The search uses a spatial hash and a local equirectangular
approximation at 50 degrees north. Square grid centres are estimated by the
mean of the four vertices. Equal names are pooled. Up to two names with at
least 20% each of total cluster population are displayed, ordered by vote
then Polish alphabetical order. Unmatched cells remain in the denominator.
Missing context or insufficient support leaves the cluster ID. Names provide
orientation only. No reverse geocoding service or new map download is used.

The filter changes the displayed cells, legend and resident count. Metrics
remain area-wide. The CSV includes all clusters of the selected type and
budget. Choosing a cluster reveals its class group if currently hidden.
At 15 minutes the pilot combined gap filter should yield 276,903 residents.
