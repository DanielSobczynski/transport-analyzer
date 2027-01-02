import {
  copyFileSync,
  existsSync,
  mkdirSync,
  readFileSync,
  renameSync,
  mkdtempSync,
} from "node:fs";
import { join, resolve } from "node:path";
import { execFileSync } from "node:child_process";
import assert from "node:assert/strict";

const source = process.argv[2];
if (!source) throw Error("Supply an Equity preview directory");
const input = resolve(source, "data");
const catalog = JSON.parse(readFileSync(join(input, "manifest.json")));
assert.equal(catalog.scenarios.length, 60, "Expected 60 pilot maps");
assert.equal(catalog.cells, 33657);
assert.equal(catalog.residents, 1162391);
assert(catalog.equity, "Choose an Equity preview");
mkdirSync("build", { recursive: true });
const tmp = mkdtempSync("build/v0.2.0-");
const dest = join(tmp, "candidate");
mkdirSync(join(dest, "data"), { recursive: true });
mkdirSync(join(dest, "vendor"));
const files = [
  "app.mjs",
  "app.css",
  "index.html",
  "equity.mjs",
  "equity.css",
  "vendor/maplibre-gl.js",
  "vendor/maplibre-gl.css",
  "vendor/maplibre-license.txt",
];
for (const f of files) copyFileSync(join("web/app", f), join(dest, f));
copyFileSync("web/data-reader.mjs", join(dest, "data-reader.mjs"));
const assets = [
  ...Object.values(catalog.layers),
  ...catalog.scenarios.map((s) => s.times),
  catalog.equity,
];
const names = new Set();
for (const a of assets) {
  assert(
    /^[a-f0-9]{64}\.bin$/.test(a.file) && a.encoding === "gzip",
    "Expected compact assets",
  );
  names.add(a.file);
}
for (const f of ["manifest.json", "profiles.json", ...names])
  copyFileSync(join(input, f), join(dest, "data", f));
const profiles = JSON.parse(readFileSync(join(dest, "data/profiles.json")));
for (const s of catalog.scenarios)
  for (const m of catalog.thresholds_min) {
    const values = profiles.series[[s.origin_idx, s.date, m].join("|")];
    assert.equal(values.length, 193);
    const [h, min] = s.start.split(":").map(Number);
    const metric = s.metrics.find(
      (v) => v.minutes === m && v.mode === "combined",
    );
    assert.deepEqual(
      values[((h - 6) * 60 + min) / 5],
      profiles.fields.map((k) => metric[k]),
    );
  }
assert(readFileSync(join(dest, "index.html"), "utf8").includes("v0.2.0<"));
for (const file of ["app.mjs", "equity.mjs"])
  execFileSync(process.execPath, ["--check", join(dest, file)]);
execFileSync(
  process.execPath,
  ["web/verify.mjs", join(dest, "data"), "--equity"],
  { stdio: "inherit" },
);
if (process.argv.includes("--promote")) {
  const backup = join(tmp, "previous-pages");
  if (existsSync("pages")) renameSync("pages", backup);
  try {
    renameSync(dest, "pages");
  } catch (err) {
    if (existsSync(backup)) renameSync(backup, "pages");
    throw err;
  }
  console.log("Prepared pages locally. Backup if present:", backup);
} else console.log("Preview:", dest);
