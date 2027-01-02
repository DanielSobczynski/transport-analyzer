// Local approximation for the Kraków study area. Place nodes are reference points.
export function labelClusters(cells, context, groups) {
  const buckets = new Map(),
    cache = new Map(),
    radius = 2000;
  const xy = ([x, y]) => [x * 71475, y * 111200];
  const bin = (x) => Math.floor(x / radius);
  for (const f of context?.features ?? []) {
    if (f.geometry?.type !== "Point" || f.properties?.kind !== "place")
      continue;
    const name = String(f.properties.name ?? "").trim();
    if (!name) continue;
    const [x, y] = xy(f.geometry.coordinates),
      key = bin(x) + ":" + bin(y);
    if (!buckets.has(key)) buckets.set(key, []);
    buckets.get(key).push({ x, y, name });
  }
  function nearest(id) {
    if (cache.has(id)) return cache.get(id);
    const { type, coordinates } = cells[id].geometry;
    const ring = type === "Polygon" ? coordinates[0] : coordinates[0][0];
    const [x, y] = xy(
      [0, 1].map(
        (k) => ring.slice(1).reduce((s, v) => s + v[k], 0) / (ring.length - 1),
      ),
    );
    let best = radius ** 2,
      name = "";
    for (let i = bin(x) - 1; i <= bin(x) + 1; i++)
      for (let j = bin(y) - 1; j <= bin(y) + 1; j++) {
        for (const p of buckets.get(i + ":" + j) ?? []) {
          const d = (p.x - x) ** 2 + (p.y - y) ** 2;
          if (d < best || (d === best && (!name || p.name < name))) {
            best = d;
            name = p.name;
          }
        }
      }
    cache.set(id, name);
    return name;
  }
  for (const r of groups) {
    const votes = new Map();
    for (const id of r.ids) {
      const name = nearest(id);
      if (name)
        votes.set(
          name,
          (votes.get(name) ?? 0) + cells[id].properties.population,
        );
    }
    const ranked = [...votes].sort(
      (a, b) => b[1] - a[1] || a[0].localeCompare(b[0], "pl"),
    );
    r.near = ranked
      .filter(([, pop]) => pop >= 0.2 * r.residents)
      .slice(0, 2)
      .map(([name]) => name)
      .join(" / ");
  }
}
export function csvName(value) {
  const clean = value.replace(/[\r\n\t]/g, " ").replace(/"/g, '""');
  return '"' + (/^\s*[=+@-]/.test(clean) ? "'" : "") + clean + '"';
}
export function shown(k, v) {
  if (v === "all") return true;
  if (v === "gaps") return k <= 2 || k === 6;
  if (v === "schedule") return k <= 2;
  return k === Number(v);
}
// Remove shared grid edges using the original, untiled web coordinates.
export function perimeter(cells, ids) {
  const edges = new Map();
  for (const id of ids) {
    const { type, coordinates } = cells[id].geometry;
    const rings = type === "Polygon" ? coordinates : coordinates.flat();
    for (const ring of rings) {
      for (let i = 1; i < ring.length; i++) {
        const a = ring[i - 1],
          b = ring[i];
        const key = String(a) < String(b) ? a + "|" + b : b + "|" + a;
        if (!edges.delete(key)) edges.set(key, [a, b]);
      }
    }
  }
  return {
    type: "FeatureCollection",
    features: edges.size
      ? [
          {
            type: "Feature",
            properties: {},
            geometry: {
              type: "MultiLineString",
              coordinates: [...edges.values()],
            },
          },
        ]
      : [],
  };
}

const $ = (id) => document.getElementById(id);
const fmt = (n) => n.toLocaleString("en-GB");
const pct = (n) => (n == null ? "—" : n.toFixed(2) + "%");
const palette = [
  ["#a62040", "0% with access"],
  ["#db6541", "Above 0 to <25%"],
  ["#f3b358", "25 to <50%"],
  ["#d2df92", "50 to <75%"],
  ["#6bbda1", "75 to <100%"],
  ["#007264", "100%"],
  ["#412541", "No walk link"],
  ["#9585c8", "Alternative only"],
  ["#9ba6ad", "Unmatched"],
];

export function install({
  map,
  context,
  catalog,
  cells,
  fetchAsset,
  reset,
  fail,
}) {
  const css = document.createElement("link");
  css.rel = "stylesheet";
  css.href = "./equity.css";
  document.head.append(css);
  const nav = document.querySelector("nav"),
    tab = document.createElement("button");
  tab.textContent = "Equity";
  tab.dataset.page = "equity";
  tab.setAttribute("aria-pressed", "false");
  nav.append(tab);
  const panel = document.createElement("div");
  panel.id = "equity";
  panel.hidden = true;
  nav.after(panel);
  panel.innerHTML = `
    <small>First boarding · Study area</small>
    <h2>Access to departures</h2>
    <div id="eqTimes" aria-label="Walking and waiting budget"></div>
    <p id="eqNote" role="status">Loading scenarios…</p>
    <div id="eqStats"></div>
    <p>Mean share of residents able to board. Gini measures inequality among residents with a walk link.</p>
    <div id="eqTools">
      <label>Map filter<select id="eqFilter">
      <option value="all">All classes</option><option value="gaps">Below 50% + no link</option>
      <option value="schedule">Below 50% only</option>
      ${palette.map(([, text], i) => `<option value="${i}">${text.replaceAll("<", "&lt;")}</option>`).join("")}
      </select></label>
      <label>Opacity <output id="eqOpacityValue">86%</output><input type="range" min="10" max="100" step="1" value="86" id="eqOpacity"></label>
    </div>
    <p id="eqCount" aria-live="polite"></p>
    <div class="line"><small>Largest clusters</small><button id="eqFit">Reset map</button></div>
    <select id="eqKind" aria-label="Cluster type"><option value="schedule">Boarding below 50%</option><option value="no_link">No walk link</option></select>
    <p id="eqTotal"></p>
    <div id="eqList"></div>
    <p>Ranked by population · Shared sides only. Edge shows the share near the study boundary.</p>`;
  const method = document.createElement("dialog");
  document.body.append(method);
  method.innerHTML = `<form method="dialog"><button>Close</button></form>
    <h2>First boarding</h2><p id="eqDates"></p>
    <p>Each start has equal weight. The budget includes walking and waiting for any eligible scheduled departure, regardless of direction. It does not measure reaching a destination.</p>
    <p>Gini ranges from 0 (equal availability) towards 1 (high inequality) and includes zero successes among residents with a baseline walk link. Alternative attachments and unmatched cells are excluded from both cluster rankings.</p>
    <p>Filters affect the map only. Totals, ranking and CSV retain the full budget sample. Selecting a cluster reveals its classes.</p>
    <p>Near indicates up to two nearby OSM places. Each must represent at least 20% of cluster residents by nearest place point within about 2 km. Labels are approximate and do not establish administrative boundaries.</p>
    <p>Rook clusters share sides. Queen also connects corners. Strict is the share below 25% within a schedule cluster. Edge uses a straight-line boundary band of 400, 800 or 1,200 m. Missing operators or paths may affect results.</p>`;
  let data,
    budget = 15,
    popup,
    camera,
    rows,
    bounds;
  const active = () => !panel.hidden;
  const oldSave = $("save").onclick,
    oldAbout = $("about").onclick;
  const visible = (id, on) =>
    map.setLayoutProperty(id, "visibility", on ? "visible" : "none");
  function focus(row) {
    if (
      row.ids.some(
        (id) => !shown(data[budget].classes[id], $("eqFilter").value),
      )
    ) {
      $("eqFilter").value = row.kind === "schedule" ? "schedule" : "6";
      applyFilter();
    }
    const b = new maplibregl.LngLatBounds();
    for (const id of row.ids) extend(b, cells[id].geometry.coordinates);
    map.fitBounds(b, { padding: 48, maxZoom: 14 });
    popup?.remove();
    map.getSource("eqBorder").setData(perimeter(cells, row.ids));
    for (const el of $("eqList").children)
      el.setAttribute("aria-pressed", String(el.dataset.id === row.id));
  }
  function extend(b, x) {
    if (typeof x[0] === "number") b.extend(x);
    else for (const child of x) extend(b, child);
  }
  function clearSelection() {
    popup?.remove();
    map.getSource("eqBorder").setData(perimeter(cells, []));
    for (const el of $("eqList").children)
      el.setAttribute("aria-pressed", "false");
  }
  function fit() {
    clearSelection();
    map.fitBounds(bounds, { padding: 32, duration: 300 });
  }
  function list() {
    rows = data[budget].clusters.filter((r) => r.kind === $("eqKind").value);
    $("eqTotal").textContent =
      fmt(rows.length) +
      " clusters · " +
      fmt(rows.reduce((n, r) => n + r.residents, 0)) +
      " residents";
    $("eqList").replaceChildren(
      ...rows.slice(0, 15).map((r) => {
        const el = document.createElement("button");
        el.dataset.id = r.id;
        el.title = r.id;
        el.innerHTML = `<b>#${r.rank} · ${fmt(r.residents)} residents</b><span>Edge ${pct(r.edge)}</span>
        <span>Anchor #${r.id.split("_").pop()} · Queen ${fmt(r.queen)}${r.strict == null ? "" : " · Strict " + pct(r.strict)}</span>`;
        const name = document.createElement("span");
        name.className = "eqPlace";
        name.textContent = r.near ? "Near " + r.near : "Cluster " + r.id;
        el.prepend(name);
        el.onclick = () => focus(r);
        return el;
      }),
    );
    $("eqList").scrollTop = 0;
    fit();
  }
  function opacity() {
    const a = +$("eqOpacity").value;
    $("eqOpacityValue").textContent = a + "%";
    map.setPaintProperty("eqFill", "fill-opacity", [
      "case",
      ["boolean", ["feature-state", "eqVisible"], false],
      a / 100,
      0,
    ]);
  }
  function applyFilter() {
    clearSelection();
    const d = data[budget],
      value = $("eqFilter").value;
    let count = 0,
      pop = 0;
    for (const f of cells) {
      const k = d.classes[f.id],
        eqVisible = shown(k, value);
      if (eqVisible) {
        count++;
        pop += f.properties.population;
      }
      map.setFeatureState(
        { source: "cells", id: f.id },
        { eqVisible, eq: palette[k][0] },
      );
    }
    opacity();
    $("eqCount").textContent =
      fmt(count) + " cells · " + fmt(pop) + " residents · Map only";
    $("legendTitle").textContent = "Boarding · " + budget + " min";
    $("bands").innerHTML = palette
      .filter((_, k) => shown(k, value))
      .map(
        ([color, label]) =>
          `<div><i style="background:${color}"></i>${label.replaceAll("<", "&lt;")}</div>`,
      )
      .join("");
  }
  $("eqFilter").onchange = applyFilter;
  $("eqOpacity").oninput = opacity;
  function render() {
    popup?.remove();
    const d = data[budget];
    for (const b of $("eqTimes").children)
      b.setAttribute("aria-pressed", String(+b.value === budget));
    $("eqNote").textContent =
      "Walk + wait · " + data.n + " sampled starts · All directions";
    $("eqStats").innerHTML =
      "<span>Area</span><span>Mean</span><span>Gini</span>" +
      [
        ["study_area", "Study area"],
        ["city", "Kraków"],
        ["outside_city", "Outside city"],
      ]
        .map(([key, title]) => {
          const m = d.metrics[key];
          return `<b>${title}</b><b>${pct(m.mean_pct)}</b><b>${m.gini_walk?.toFixed(3) ?? "—"}</b>`;
        })
        .join("");
    applyFilter();
    list();
  }
  function csv() {
    const fields = [
      "id",
      "near",
      "rank",
      "residents",
      "mean",
      "strict",
      "edge",
      "queen",
    ];
    const link = document.createElement("a");
    link.href = URL.createObjectURL(
      new Blob(
        [
          [
            fields.join(","),
            ...rows.map((r) =>
              fields
                .map((k) => (k === "near" ? csvName(r.near) : r[k]))
                .join(","),
            ),
          ].join("\n"),
        ],
        { type: "text/csv" },
      ),
    );
    link.download = "equity-" + budget + "-" + $("eqKind").value + ".csv";
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  }
  async function load() {
    const d = JSON.parse(
      new TextDecoder().decode(await fetchAsset(catalog.equity)),
    );
    labelClusters(
      cells,
      context,
      [5, 10, 15].flatMap((m) => d[m].clusters),
    );
    bounds = new maplibregl.LngLatBounds();
    for (const f of cells) extend(bounds, f.geometry.coordinates);
    for (const m of [5, 10, 15]) {
      const b = document.createElement("button");
      b.value = m;
      b.textContent = m + " min";
      b.onclick = () => {
        budget = m;
        render();
      };
      $("eqTimes").append(b);
    }
    $("eqDates").textContent =
      Object.values(d.days).join(" · ") +
      " / " +
      d.starts.join(", ") +
      " (Europe/Warsaw)";
    map.addLayer(
      {
        id: "eqFill",
        type: "fill",
        source: "cells",
        layout: { visibility: "none" },
        paint: {
          "fill-color": ["coalesce", ["feature-state", "eq"], "#eee"],
          "fill-opacity": 0.86,
          "fill-outline-color": "rgba(0,0,0,0)",
        },
      },
      "boundary",
    );
    map.addSource("eqBorder", { type: "geojson", data: perimeter(cells, []) });
    for (const [id, color, width] of [
      ["eqHalo", "#ffffff", 4.6],
      ["eqOutline", "#102e40", 2.3],
    ]) {
      map.addLayer({
        id,
        type: "line",
        source: "eqBorder",
        layout: { visibility: "none", "line-cap": "round" },
        paint: { "line-color": color, "line-width": width },
      });
    }
    data = d;
  }
  $("eqKind").onchange = list;
  $("eqFit").onclick = fit;
  tab.onclick = async () => {
    if (active() || tab.disabled || $("status").textContent === "Loading…")
      return;
    tab.disabled = true;
    tab.textContent = "Loading…";
    try {
      if (!data) await load();
      reset();
      camera = {
        center: map.getCenter(),
        zoom: map.getZoom(),
        bearing: map.getBearing(),
        pitch: map.getPitch(),
      };
      for (const b of nav.querySelectorAll("button")) {
        b.setAttribute("aria-pressed", String(b === tab));
        $(b.dataset.page).hidden = b !== tab;
      }
      document.body.classList.add("eqMode");
      document.querySelector("aside").scrollTop = 0;
      $("summary").hidden = $("controls").hidden = true;
      $("save").onclick = csv;
      $("about").onclick = () => method.showModal();
      visible("cells", false);
      visible("poi", false);
      visible("eqFill", true);
      visible("eqHalo", true);
      visible("eqOutline", true);
      render();
    } catch (error) {
      fail(error);
    } finally {
      tab.disabled = false;
      tab.textContent = "Equity";
    }
  };
  nav.addEventListener(
    "click",
    (event) => {
      const button = event.target.closest("button");
      if (!button || button === tab || !active()) return;
      popup?.remove();
      document.body.classList.remove("eqMode");
      panel.hidden = true;
      visible("eqFill", false);
      visible("eqHalo", false);
      visible("eqOutline", false);
      visible("cells", true);
      visible("poi", $("show").checked);
      $("save").onclick = oldSave;
      $("about").onclick = oldAbout;
      map.jumpTo(camera);
    },
    true,
  );
  map.on("click", (e) => {
    if (!active()) return;
    const f = map.queryRenderedFeatures(e.point, { layers: ["eqFill"] })[0];
    if (!f) return;
    const d = data[budget],
      k = d.classes[f.id];
    if (!shown(k, $("eqFilter").value)) {
      popup?.remove();
      return;
    }
    const row = d.clusters.find((r) => r.ids.includes(f.id));
    const text = [
      fmt(f.properties.population) + " residents",
      palette[k][1],
      k < 6 ? d.hits[f.id] + " / " + data.n + " starts" : null,
      row?.near ? "Near " + row.near : null,
      row?.id,
    ]
      .filter(Boolean)
      .join(" · ");
    popup?.remove();
    popup = new maplibregl.Popup().setLngLat(e.lngLat).setText(text).addTo(map);
  });
  return { active };
}
