import assert from "node:assert/strict";
import { checkEquity } from "../web/verify-equity.mjs";
const cells = [{ id: 0, properties: { population: 10, in_city: true } }];
const c = {
  scenarios: [{ date: "2026-12-22", start: "07:30:00" }],
  residents: 10,
};
const e = {
  bands: [
    "none",
    "very_low",
    "low",
    "moderate",
    "high",
    "all",
    "no_link",
    "alternative_only",
    "unsnapped",
  ],
  n: 1,
  days: { weekday: c.scenarios[0].date },
  starts: [c.scenarios[0].start],
};
const stats = {
  residents: 10,
  walk_covered: 10,
  successful_person_scenarios: 0,
  mean_pct: 0,
  gini_walk: null,
};
for (const m of [5, 10, 15])
  e[m] = {
    hits: [0],
    classes: [0],
    clusters: [
      {
        kind: "schedule",
        id: m + "_schedule_0",
        rank: 1,
        residents: 10,
        ids: [0],
      },
    ],
    metrics: {
      study_area: stats,
      city: stats,
      outside_city: { ...stats, residents: 0, walk_covered: 0, mean_pct: null },
    },
  };
checkEquity(e, c, cells);
for (const corrupt of [
  (x) => x[5].clusters[0].ids.push(0),
  (x) => x[10].clusters.pop(),
  (x) => (x[15].metrics.city.gini_walk = 0),
  (x) => (x[15].classes[0] = 5),
  (x) => (x[15].clusters[0].residents = 11),
  (x) => x.starts.pop(),
]) {
  const test = structuredClone(e);
  corrupt(test);
  assert.throws(() => checkEquity(test, c, cells));
}
