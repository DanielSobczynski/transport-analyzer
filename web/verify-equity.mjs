import assert from "node:assert/strict";
export function checkEquity(e, c, cells) {
  assert.deepEqual(e.bands, [
    "none",
    "very_low",
    "low",
    "moderate",
    "high",
    "all",
    "no_link",
    "alternative_only",
    "unsnapped",
  ]);
  const dates = new Set(
    Object.values(e.days).flatMap((d) => e.starts.map((t) => d + " " + t)),
  );
  assert.equal(dates.size, e.n);
  assert(e.n > 0);
  assert.deepEqual(
    dates,
    new Set(c.scenarios.map((s) => s.date + " " + s.start)),
  );
  const pop = cells.map((f, i) => {
    assert.equal(f.id, i);
    assert(
      Number.isSafeInteger(f.properties.population) &&
        f.properties.population >= 0,
    );
    return f.properties.population;
  });
  assert.equal(
    pop.reduce((a, b) => a + b, 0),
    c.residents,
  );
  for (const m of [5, 10, 15]) {
    const { hits, classes, clusters, metrics } = e[m];
    assert.equal(hits.length, cells.length);
    assert.equal(classes.length, cells.length);
    const expected = new Map();
    for (const [i, h] of hits.entries()) {
      assert(Number.isInteger(h) && h >= 0 && h <= e.n);
      if (m > 5) assert(h >= e[m - 5].hits[i]);
      const k = classes[i];
      assert(Number.isInteger(k) && k >= 0 && k <= 8);
      if (k < 6) assert.equal(k, h === 0 ? 0 : 1 + Math.floor((4 * h) / e.n));
      else assert.equal(h, 0);
      if (pop[i] && (k < 3 || k === 6))
        expected.set(i, k === 6 ? "no_link" : "schedule");
    }
    const last = { schedule: Infinity, no_link: Infinity },
      rank = { schedule: 0, no_link: 0 };
    for (const r of clusters) {
      assert(["schedule", "no_link"].includes(r.kind));
      assert.equal(r.rank, ++rank[r.kind]);
      assert(r.residents > 0 && r.residents <= last[r.kind]);
      last[r.kind] = r.residents;
      let total = 0,
        anchor = Infinity;
      for (const i of r.ids) {
        assert.equal(
          expected.get(i),
          r.kind,
          "Duplicate or invalid cluster cell " + i,
        );
        expected.delete(i);
        total += pop[i];
        anchor = Math.min(anchor, i);
      }
      assert.equal(r.residents, total);
      assert.equal(r.id, [m, r.kind, anchor].join("_"));
    }
    assert.equal(expected.size, 0, "Missing cluster cells");
    for (const area of ["study_area", "city", "outside_city"]) {
      const hist = Array(e.n + 1).fill(0);
      let total = 0,
        success = 0;
      for (const [i, w] of pop.entries()) {
        if (
          area !== "study_area" &&
          Boolean(cells[i].properties.in_city) !== (area === "city")
        )
          continue;
        total += w;
        if (classes[i] < 6) {
          hist[hits[i]] += w;
          success += hits[i] * w;
        }
      }
      let mass = 0,
        score = 0,
        dist = 0;
      hist.forEach((w, h) => {
        dist += w * (h * mass - score);
        mass += w;
        score += h * w;
      });
      const v = metrics[area];
      assert.equal(v.residents, total);
      assert.equal(v.walk_covered, mass);
      assert.equal(v.successful_person_scenarios, success);
      assert.equal(v.mean_pct, total ? (100 * success) / (total * e.n) : null);
      assert.equal(v.gini_walk, score ? dist / (mass * score) : null);
    }
    console.log("Equity", m, "min verified", rank);
  }
}
