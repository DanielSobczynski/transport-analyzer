# Equity methods and v0.2.0 release

Each of 33,657 populated cells represents residents at the grid centroid.
The model uses a 4.8 km/h walk speed. A success requires an eligible scheduled
departure within the combined walking and waiting budget. We sample 06:30,
07:30, 12:00, 16:30 and 20:00 Warsaw time on 22 and 25 December 2026 and
9 and 10 January 2027. All 20 starts have equal weight. Similar holiday and
Sunday results do not establish that the timetables are identical.

Mean availability divides successful resident-scenarios by all resident-scenarios.
Gini compares hit counts among baseline walkable residents, including zero hits.
It is undefined when all counts are zero. Neither statistic measures demand.

| 15-minute budget | Mean | Gini among walkable residents |
| --- | ---: | ---: |
| Study area | 73.79% | 0.148 |
| Kraków | 93.78% | 0.029 |
| Outside Kraków | 29.50% | 0.408 |

At the baseline threshold, 160,551 people lived in walkable cells with
0–9 successes. Another 116,352 had no modelled walk link within budget.
Alternative-only attachments and unmatched cells are separate. Changing
rook to queen adjacency reduced schedule components from 1,210 to 657
without changing population. Coverage of services outside Kraków requires
local validation. See [sensitivity](sprint-7.7.md) and [map controls](sprint-7.8.2.md).

## Local preparation

Start with the Sprint 7.8 Equity preview. Stop any server using pages before
replacing the local directory. Run from the repository root with Node 22 or later.

    node tests/equity-perimeter.mjs
    node tests/equity-places.mjs
    node tests/equity-release.mjs
    node web/release.mjs "$equitySite" --promote
    python -m http.server 8000 --directory pages

Omit --promote to produce an isolated candidate in build. Promotion uses
the latest web source, checks profiles at all mapped departures, validates
the map and Equity assets, then moves the existing pages directory to the
printed backup path. Keep that backup until public verification. Generated
data and build directories are excluded from Git except for pages.

Check all four tabs, 15-minute combined gaps (276,903 residents), local place
labels, class filtering, CSV, and the previous Explore controls. Review staged
files. Push the release commit to main, wait for Python checks and manually
run Deploy Transport Analyzer on main with publish_release enabled. It targets
the deployed commit and refuses to replace an existing tag. For a deployment
retry after tag creation leave publish_release disabled. To roll back, restore
the previous matching source and pages from Git and redeploy without tagging.
