import assert from "node:assert/strict";
import { labelClusters, shown, csvName } from "../web/app/equity.mjs";
const cells = [0, 1, 2].map((i) => {
  const x = 19 + i / 100;
  return {
    properties: { population: [60, 20, 20][i] },
    geometry: {
      type: "Polygon",
      coordinates: [
        [
          [x, 50],
          [x + 0.001, 50],
          [x + 0.001, 50.001],
          [x, 50.001],
          [x, 50],
        ],
      ],
    },
  };
});
const features = ["Łąki", "Potok", "Wola"].map((name, i) => ({
  geometry: { type: "Point", coordinates: [19 + i / 100, 50] },
  properties: { kind: "place", name },
}));
const rows = [{ ids: [0, 1, 2], residents: 100 }];
labelClusters(cells, { features }, rows);
assert.equal(rows[0].near, "Łąki / Potok");
labelClusters(cells, undefined, rows);
assert.equal(rows[0].near, "");
features[0].geometry.coordinates = [19.5, 50];
labelClusters(cells, { features: [features[0]] }, rows);
assert.equal(rows[0].near, "");
assert.deepEqual(
  [0, 1, 2, 3, 4, 5, 6, 7, 8].filter((k) => shown(k, "gaps")),
  [0, 1, 2, 6],
);
assert.equal(shown(5, "5"), true);
assert.equal(shown(6, "schedule"), false);
assert.equal(csvName('A, "B"'), '"A, ""B"""');
assert.equal(csvName("=1"), '"\'=1"');
