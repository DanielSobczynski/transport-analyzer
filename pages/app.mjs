import { decode, verify, fetchAsset } from "./data-reader.mjs";
const $ = (id) => document.getElementById(id),
  num = (n) => n.toLocaleString("en-GB");
const choose = (id, opts) =>
  $(id).replaceChildren(...opts.map(([v, t]) => new Option(t, v)));
const pretty = (s) => s[0].toUpperCase() + s.slice(1);
const time = (s) =>
  s === 65535 ? "Outside horizon" : Math.floor(s / 60) + "m " + (s % 60) + "s";
const dateLabel = (s) =>
  pretty(s.day) + " · " + s.date.slice(8) + "/" + s.date.slice(5, 7);
const palette = {
  time: [
    ["#ffe398", "0–15 min"],
    ["#64cbb0", "15–30 min"],
    ["#168a90", "30–45 min"],
    ["#224978", "45–60 min"],
  ],
  gain: [
    ["#b9c9cc", "Walk fastest / tie"],
    ["#85d5bb", "Up to 10 min"],
    ["#269f95", "10–20 min"],
    ["#086276", "20–30 min"],
    ["#1d3860", "Over 30 min"],
    ["#ec914c", "Walk beyond horizon"],
  ],
  change: [
    ["#da6551", "Lost"],
    ["#b4cbd0", "Reachable in both"],
    ["#007e69", "Gained"],
  ],
};
function fail(e) {
  $("error").hidden = false;
  $("error").textContent = e.message;
  $("status").textContent = "Check failed";
  console.error(e);
}
const get = async (f) => {
  const r = await fetch("./data/" + f);
  if (!r.ok) throw Error("Missing " + f);
  return r.json();
};
async function init() {
  const [c, p] = await Promise.all([
    get("manifest.json"),
    get("profiles.json"),
  ]);
  const all = c.scenarios,
    layers = {},
    cache = new Map(),
    pins = new Map();
  await Promise.all(
    Object.entries(c.layers).map(async ([k, a]) => {
      layers[k] = JSON.parse(new TextDecoder().decode(await fetchAsset(a)));
    }),
  );
  const days = [...new Map(all.map((s) => [s.day, dateLabel(s)]))],
    origins = [...new Map(all.map((s) => [s.origin_idx, s.name]))];
  choose("origin", origins);
  choose("day", days);
  choose("reference", days);
  choose(
    "start",
    [...new Set(all.map((s) => s.start))].map((t) => [t, t.slice(0, 5)]),
  );
  const params = new URLSearchParams(location.search);
  const initial =
    all.find((s) => s.id === params.get("id")) ||
    all.find(
      (s) =>
        s.code === "517-01" && s.day === "holiday" && s.start === "07:30:00",
    ) ||
    all[0];
  $("origin").value = initial.origin_idx;
  $("day").value = initial.day;
  $("start").value = initial.start;
  $("reference").value = c.baseline;
  let budget = 60,
    version = 0,
    current = null,
    popup;
  for (const m of c.thresholds_min) {
    const button = document.createElement("button");
    button.textContent = m + " min";
    button.onclick = () => {
      budget = m;
      update();
    };
    $("budget").append(button);
  }
  $("provenance").textContent =
    "GTFS " +
    c.snapshot +
    " · " +
    c.minimum_s +
    " s minimum transfer · " +
    c.timezone +
    " · " +
    c.attribution;
  const map = new maplibregl.Map({
    container: "map",
    attributionControl: false,
    style: {
      version: 8,
      sources: {},
      layers: [
        {
          id: "base",
          type: "background",
          paint: { "background-color": "#edf1ee" },
        },
      ],
    },
    center: [19.95, 50.05],
    zoom: 10,
    maxZoom: 17,
  });
  map.on("error", (e) => fail(e.error));
  map.addControl(
    new maplibregl.NavigationControl({ showCompass: false }),
    "top-right",
  );
  map.addControl(new maplibregl.ScaleControl(), "bottom-left");
  const bounds = new maplibregl.LngLatBounds();
  for (const f of layers.city.features)
    for (const v of f.geometry.type === "Polygon"
      ? f.geometry.coordinates.flat()
      : f.geometry.coordinates.flat(2))
      bounds.extend(v);
  const fit = () =>
    map.fitBounds(bounds, {
      padding: { top: 80, right: 35, left: 35, bottom: 50 },
      duration: 0,
      bearing: 0,
      pitch: 0,
    });
  $("fit").onclick = fit;
  $("about").onclick = () => $("method").showModal();
  if (!map.isStyleLoaded())
    await new Promise((resolve) => map.once("load", resolve));
  fit();
  window.matchMedia("(max-width: 760px)").addEventListener("change", () => {
    map.resize();
    fit();
  });
  function source(id, data) {
    map.addSource(id, { type: "geojson", data, tolerance: 0.35 });
  }
  source("city", layers.city);
  map.addLayer({
    id: "town",
    type: "fill",
    source: "city",
    paint: { "fill-color": "#fafbf8" },
  });
  if (layers.streets) {
    source("streets", layers.streets);
    map.addLayer({
      id: "streets",
      type: "line",
      source: "streets",
      paint: {
        "line-color": "#cdd6d5",
        "line-width": ["interpolate", ["linear"], ["zoom"], 9, 0.18, 15, 1.6],
      },
    });
  }
  const contextIds = layers.streets ? ["streets"] : [];
  const labels = document.createElement("div");
  labels.id = "names";
  map.getCanvasContainer().append(labels);
  if (layers.context) {
    source("context", layers.context);
    for (const [kind, color, width] of [
      ["green", "#d9ead5"],
      ["water", "#83bfdf"],
      ["collector", "#c5d0d2", 1.4],
      ["artery", "#aec0c5", 2.4],
      ["stream", "#9bcfe5", 1],
      ["canal", "#91c8e0", 1.6],
      ["river", "#89c1de", 2.2],
      ["vistula", "#83bfdf", 4.8],
    ]) {
      const paint = width
        ? {
            "line-color": color,
            "line-width": [
              "interpolate",
              ["linear"],
              ["zoom"],
              9,
              width * 0.24,
              13,
              width,
              16,
              width * 3,
            ],
          }
        : { "fill-color": color };
      map.addLayer({
        id: kind,
        type: width ? "line" : "fill",
        source: "context",
        filter: ["==", ["get", "kind"], kind],
        paint,
        minzoom: kind === "stream" ? 12 : kind === "collector" ? 10 : 0,
      });
      contextIds.push(kind);
    }
    const places = layers.context.features
      .filter((f) => f.properties.kind === "place")
      .sort((a, b) => a.properties.rank - b.properties.rank);
    const measure = document.createElement("canvas").getContext("2d");
    measure.font = "600 12px system-ui";
    function drawNames() {
      labels.replaceChildren();
      if ($("base").value !== "geo") return;
      const boxes = origins.map(([id]) => {
        const { x, y } = map.project(
          all.find((s) => s.origin_idx === id).coordinates,
        );
        return [x, y - 16, 68];
      });
      for (const f of places) {
        const { rank, name } = f.properties;
        if (map.getZoom() < [7, 9, 10, 11, 11, 13][rank]) continue;
        const { x, y } = map.project(f.geometry.coordinates),
          w = measure.measureText(name).width / 2 + 11;
        if (
          (x - w < 165 && y > labels.clientHeight - 195 && $("legend").open) ||
          x < w ||
          y < 63 ||
          x > labels.clientWidth - w ||
          y > labels.clientHeight - 32 ||
          boxes.some(
            ([u, v, r]) => Math.abs(x - u) < w + r && Math.abs(y - v) < 33,
          )
        )
          continue;
        const el = document.createElement("span");
        el.className = "placeLabel";
        el.textContent = name;
        el.style.left = x + "px";
        el.style.top = y + "px";
        labels.append(el);
        boxes.push([x, y, w]);
      }
    }
    $("base").add(new Option("Geographic", "geo"), 0);
    $("base").value = "geo";
    map.on("movestart", () => labels.replaceChildren());
    map.on("moveend", drawNames);
    $("legend").ontoggle = drawNames;
    $("base").addEventListener("change", drawNames);
    drawNames();
  }
  $("base").onchange = () => {
    for (const id of contextIds)
      map.setLayoutProperty(
        id,
        "visibility",
        $("base").value === "geo" ||
          ($("base").value === "local" && id === "streets")
          ? "visible"
          : "none",
      );
  };
  $("sourceNote").textContent = layers.context
    ? "OSM · Selected roads, water, green areas and places."
    : "Build with --pbf to add water, green areas and places.";
  $("opacity").oninput = () => {
    map.setPaintProperty("cells", "fill-opacity", +$("opacity").value / 100);
    $("pct").textContent = $("opacity").value + "%";
  };
  source("cells", layers.cells);
  map.addLayer({
    id: "cells",
    type: "fill",
    source: "cells",
    paint: {
      "fill-color": ["coalesce", ["feature-state", "shade"], "#dce4e4"],
      "fill-opacity": 0.88,
      "fill-outline-color": "rgba(0,0,0,0)",
    },
  });
  map.addLayer({
    id: "boundary",
    type: "line",
    source: "city",
    paint: { "line-color": "#536b75", "line-width": 2.1 },
  });
  source("poi", layers.poi);
  map.addLayer({
    id: "poi",
    type: "circle",
    source: "poi",
    layout: { visibility: "none" },
    paint: {
      "circle-radius": ["interpolate", ["linear"], ["zoom"], 9, 1.5, 15, 5],
      "circle-opacity": [
        "case",
        ["boolean", ["feature-state", "visible"], false],
        0.85,
        0,
      ],
      "circle-color": "#142835",
    },
  });
  for (const [idx, name] of origins) {
    const pin = document.createElement("button");
    pin.className = "pin";
    pin.setAttribute("aria-label", name);
    const caption = document.createElement("span");
    caption.textContent = name;
    pin.append(caption);
    pin.title = name;
    pin.onclick = () => {
      $("origin").value = idx;
      update();
    };
    new maplibregl.Marker({ element: pin })
      .setLngLat(all.find((s) => s.origin_idx === idx).coordinates)
      .addTo(map);
    pins.set(idx, pin);
  }
  map.addControl(
    new maplibregl.AttributionControl({
      customAttribution:
        'ZTP Kraków · <a href="https://www.openstreetmap.org/copyright">© OpenStreetMap contributors</a> · ODbL 1.0',
      compact: false,
    }),
    "bottom-right",
  );
  function find(day) {
    return all.find(
      (s) =>
        s.day === day &&
        s.origin_idx === +$("origin").value &&
        s.start === $("start").value,
    );
  }
  async function load(s) {
    if (!s) throw Error("Unavailable scenario");
    if (!cache.has(s.id))
      cache.set(
        s.id,
        fetchAsset(s.times).then((buffer) => {
          const t = decode(c, buffer);
          verify(c, layers, s, t);
          return t;
        }),
      );
    return cache.get(s.id);
  }
  const stamp = (i) =>
    new Date((360 + i * 5) * 60000).toISOString().slice(11, 16);
  const index = (t) => ((+t.slice(0, 2) - 6) * 60 + Number(t.slice(3, 5))) / 5;
  function chart() {
    if (!current) return;
    const { s, b } = current,
      k = p.fields.indexOf($("area").value + $("measure").value);
    const series = (d) =>
      p.series[[d.origin_idx, d.date, budget].join("|")].map((r) => r[k]);
    const a = series(s),
      base = series(b),
      t = +$("cursor").value,
      peak = Math.max(...a, ...base, 1);
    const W = $("wide").open && innerWidth > 700 ? 900 : 360,
      H = W > 400 ? 270 : 156;
    const x = (i) => 48 + ((W - 70) * i) / 192,
      y = (v) => H - 24 - ((H - 42) * v) / peak;
    const smooth = $("smooth").checked;
    const line = (arr, color, dash) =>
      '<polyline fill="none" stroke="' +
      color +
      '" stroke-width="1.6" stroke-dasharray="' +
      dash +
      '" points="' +
      arr
        .map(
          (v, i) =>
            x(i) +
            "," +
            y(smooth && i && i < 192 ? (arr[i - 1] + v + arr[i + 1]) / 3 : v),
        )
        .join(" ") +
      '"/>';
    const svg = $("chart");
    svg.setAttribute("viewBox", "0 0 " + W + " " + H);
    const txt = (u, v, str, anchor = "middle") =>
      '<text x="' +
      u +
      '" y="' +
      v +
      '" font-size="11" fill="#466574" text-anchor="' +
      anchor +
      '">' +
      str +
      "</text>";
    const mark = (i, color, r) =>
      '<circle cx="' +
      x(i) +
      '" cy="' +
      y(a[i]) +
      '" r="' +
      r +
      '" fill="' +
      color +
      '" stroke="white"/>';
    const rule = (i, color) =>
      '<path d="M' +
      x(i) +
      " 12V" +
      (H - 22) +
      '" stroke="' +
      color +
      '" stroke-width="1.5"/>';
    const low = Math.min(...a),
      high = Math.max(...a),
      mean = a.reduce((s, v) => s + v, 0) / a.length;
    const cv = mean
      ? (100 *
          Math.sqrt(
            a.reduce((s, v) => s + (v - mean) ** 2, 0) / (a.length - 1),
          )) /
        mean
      : null;
    const lo = a.indexOf(low),
      hi = a.indexOf(high);
    svg.innerHTML =
      [0, 0.5, 1]
        .map(
          (f) =>
            '<path d="M48 ' +
            y(f * peak) +
            "H" +
            (W - 22) +
            '" stroke="#dce8e7"/>' +
            txt(
              43,
              y(f * peak) + 4,
              new Intl.NumberFormat("en", {
                notation: "compact",
                maximumFractionDigits: 1,
              }).format(peak * f),
              "end",
            ),
        )
        .join("") +
      [0, 48, 96, 144, 192].map((i) => txt(x(i), H - 5, stamp(i))).join("") +
      line(base, "#956e94", "4 3") +
      line(a, "#008574", "none") +
      rule(index(s.start), "#133647") +
      [...$("start").options]
        .map((o) => mark(index(o.value), "#133647", 3))
        .join("") +
      mark(lo, "#c64c38", 4) +
      mark(hi, "#008574", 4) +
      rule(t, "#e37c30") +
      mark(t, "#e37c30", 4);
    $("chartLabel").textContent =
      pretty(s.day) + " · solid / " + pretty(b.day) + " · dashed";
    $("mapTime").textContent =
      s.name +
      " · Map " +
      s.start.slice(0, 5) +
      " · " +
      budget +
      " min · " +
      ($("area").value ? "Kraków" : "Study area") +
      " · Combined profile";
    $("readout").textContent =
      "Profile " +
      stamp(t) +
      " · " +
      num(a[t]) +
      " vs " +
      num(base[t]) +
      (t < 192 ? " · Δ5 min " + num(a[t + 1] - a[t]) : "");
    $("stats").innerHTML = [
      ["Mean", num(Math.round(mean))],
      ["Median", num([...a].sort((a, b) => a - b)[96])],
      ["CV", cv === null ? "—" : cv.toFixed(2) + "%"],
      ["Low " + stamp(lo), num(low)],
      ["High " + stamp(hi), num(high)],
    ]
      .map(([label, v]) => "<div>" + label + "<b>" + v + "</b></div>")
      .join("");
    $("tip").textContent = stamp(t) + " · " + num(a[t]) + " vs " + num(base[t]);
    $("tip").style[t > 96 ? "right" : "left"] = "0";
    $("tip").style[t > 96 ? "left" : "right"] = "auto";
  }
  $("chart").onpointermove = (e) => {
    const r = $("chart").getBoundingClientRect(),
      width = $("chart").viewBox.baseVal.width;
    $("cursor").value = Math.round(
      ((((e.clientX - r.left) * width) / r.width - 48) * 192) / (width - 70),
    );
    $("tip").hidden = false;
    chart();
  };
  $("chart").onpointerleave = () => ($("tip").hidden = true);
  $("smooth").onchange = chart;
  $("expand").onclick = () => {
    if ($("wide").open) return $("wide").close();
    $("wide").append($("profile"));
    $("expand").textContent = "Close ×";
    $("wide").showModal();
    chart();
  };
  $("wide").onclose = () => {
    $("analytics").append($("profile"));
    $("expand").textContent = "Expand ↗";
    chart();
  };
  $("swap").onclick = () => {
    const v = $("day").value;
    $("day").value = $("reference").value;
    $("reference").value = v;
    update();
  };
  for (const button of document.querySelectorAll("nav button"))
    button.onclick = () => {
      const page = button.dataset.page,
        priorView = $("view").value;
      for (const b of document.querySelectorAll("nav button")) {
        const active = b === button;
        b.setAttribute("aria-pressed", active);
        $(b.dataset.page).hidden = !active;
      }
      $("summary").hidden = page === "explore";
      $("controls").hidden = page !== "explore";
      if (page === "compare") $("view").value = "change";
      if (page === "explore" && $("view").value === "change")
        $("view").value = "time";
      $("cursor").value = index($("start").value);
      document.querySelector("aside").scrollTop = 0;
      if (priorView === $("view").value && current) return display();
      update();
    };
  const shades = [];
  const totals = {};
  for (const prefix of ["", "city_"]) {
    const inScope = (f) => !prefix || f.properties.in_city;
    totals[prefix + "residents"] = layers.cells.features
      .filter(inScope)
      .reduce((t, f) => t + f.properties.population, 0);
    totals[prefix + "poi"] = layers.poi.features.filter(inScope).length;
  }
  function display() {
    const { s, b, a, ref } = current,
      mode = $("mode").value,
      field = $("area").value;
    const row = (q) =>
      q.metrics.find((r) => r.mode === mode && r.minutes === budget);
    for (const [id, k] of [
      ["res", "residents"],
      ["poi", "poi"],
    ]) {
      const value = row(s)[field + k],
        prev = row(b)[field + k],
        delta = value - prev;
      $(id).textContent = num(value);
      $("c" + id).textContent = totals[field + k]
        ? ((100 * value) / totals[field + k]).toFixed(2) + "% coverage"
        : "—";
      $("d" + id).textContent =
        (delta > 0 ? "+" : "") +
        num(delta) +
        (prev ? " (" + ((100 * delta) / prev).toFixed(1) + "%)" : "");
      $("d" + id).style.color = delta < 0 ? "#ffbd99" : "#96ebd0";
    }
    $("summary").textContent = [
      s.name,
      dateLabel(s),
      s.start.slice(0, 5),
      budget + " min",
      $("mode").selectedOptions[0].textContent,
    ].join(" · ");
    $("comparison").innerHTML = c.thresholds_min
      .map((m) => {
        const amount = (q) =>
          q.metrics.find((r) => r.mode === mode && r.minutes === m)[
            field + "residents"
          ];
        const v = amount(s),
          w = amount(b);
        return (
          '<tr class="' +
          (m === budget ? "active" : "") +
          '"><td>' +
          m +
          " min</td><td>" +
          num(v) +
          "</td><td>" +
          num(w) +
          "</td><td>" +
          (v > w ? "+" : "") +
          num(v - w) +
          "</td></tr>"
        );
      })
      .join("");
    $("note").textContent =
      "Change vs " +
      dateLabel(b) +
      " at " +
      b.start.slice(0, 5) +
      " · " +
      s.offset_m +
      " m from " +
      s.code;
    const view = $("view").value,
      colors = palette[view],
      limit = budget * 60;
    const visible = (id, f) => !field || f.properties.in_city;
    for (const f of layers.cells.features) {
      const i = f.id,
        v = a[mode][i],
        w = ref[mode][i],
        d = a.walk_only[i] - v;
      let band = -1;
      if (visible(i, f)) {
        if (view === "change")
          band = v <= limit ? (w <= limit ? 1 : 2) : w <= limit ? 0 : -1;
        else if (v <= limit)
          band =
            view === "time"
              ? Math.max(0, Math.ceil(v / 900) - 1)
              : a.walk_only[i] === 65535
                ? 5
                : Math.min(4, Math.ceil(d / 600));
      }
      const shade = band < 0 ? "rgba(181,198,200,0.24)" : colors[band][0];
      if (shades[i] !== shade) {
        map.setFeatureState({ source: "cells", id: i }, { shade });
        shades[i] = shade;
      }
    }
    if ($("show").checked)
      for (const f of layers.poi.features)
        map.setFeatureState(
          { source: "poi", id: f.id },
          { visible: visible(f.id, f) && a[mode][f.id] <= limit },
        );
    map.setLayoutProperty(
      "poi",
      "visibility",
      $("show").checked ? "visible" : "none",
    );
    for (const [id, pin] of pins)
      pin.classList.toggle("active", id === s.origin_idx);
    $("legendTitle").textContent = $("view").selectedOptions[0].textContent;
    $("bands").innerHTML = colors
      .slice(0, view === "time" ? budget / 15 : colors.length)
      .map(
        ([color, label]) =>
          '<div><i style="background:' + color + '"></i>' + label + "</div>",
      )
      .join("");
    $("until").textContent =
      "Arrive by " +
      new Date(
        (+s.start.slice(0, 2) * 60 + Number(s.start.slice(3, 5)) + budget) *
          60000,
      )
        .toISOString()
        .slice(11, 16);
    [...$("budget").children].forEach((el, i) =>
      el.setAttribute("aria-pressed", String(c.thresholds_min[i] === budget)),
    );
    chart();
  }
  async function update() {
    const token = ++version;
    popup?.remove();
    current = null;
    $("status").textContent = "Loading…";
    $("error").hidden = true;
    const s = find($("day").value),
      b = find($("reference").value);
    if ($("view").value === "gain") $("mode").value = "combined";
    $("mode").disabled = $("view").value === "gain";
    try {
      const [a, ref] = await Promise.all([load(s), load(b)]);
      if (token !== version) return;
      current = { a, ref, s, b };
      display();
      $("status").textContent = "✓ Verified";
    } catch (e) {
      if (token === version) fail(e);
    }
  }
  let equity;
  map.on("click", (e) => {
    if (equity?.active()) return;
    if (!current) return;
    const mode = $("mode").value;
    const f = map
      .queryRenderedFeatures(e.point, { layers: ["cells", "poi"] })
      .find(
        (f) =>
          f.layer.id === "cells" ||
          (current.a[mode][f.id] <= budget * 60 &&
            (!$("area").value || f.properties.in_city)),
      );
    if (!f) return;
    const card = document.createElement("div"),
      id = f.id;
    for (const v of [
      f.properties.category || num(f.properties.population) + " residents",
      "Point #" + id + " · Origin #" + current.s.origin_idx,
      "Walking · " + time(current.a.walk_only[id]),
      "Via transit · " + time(current.a.via_transit[id]),
      "Selected · " + time(current.a[mode][id]),
      "Reference · " + time(current.ref[mode][id]),
    ]) {
      const line = document.createElement("div");
      line.textContent = v;
      card.append(line);
    }
    popup?.remove();
    popup = new maplibregl.Popup()
      .setLngLat(e.lngLat)
      .setDOMContent(card)
      .addTo(map);
  });
  $("save").onclick = () => {
    if (!current) return;
    const { s, b } = current,
      field = $("area").value,
      mode = $("mode").value;
    const text = [
      "date,origin_idx,departure,minutes,mode,area,residents,poi",
      ...[s, b].flatMap((o) =>
        o.metrics
          .filter((r) => r.mode === mode)
          .map((r) =>
            [
              o.date,
              o.origin_idx,
              o.start,
              r.minutes,
              mode,
              field ? "city" : "extent",
              r[field + "residents"],
              r[field + "poi"],
            ].join(","),
          ),
      ),
    ].join("\n");
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([text], { type: "text/csv" }));
    link.download = "accessibility-" + s.id + ".csv";
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  };
  $("cursor").oninput = chart;
  $("measure").onchange = chart;
  for (const id of [
    "origin",
    "day",
    "start",
    "mode",
    "reference",
    "view",
    "area",
    "show",
  ])
    $(id).onchange = update;
  const sync = () => {
    const t = $("start").value;
    $("cursor").value = ((+t.slice(0, 2) - 6) * 60 + Number(t.slice(3, 5))) / 5;
  };
  $("start").onchange = () => {
    sync();
    update();
  };
  sync();
  await update();
  if (c.equity) {
    const { install } = await import("./equity.mjs");
    equity = install({ map, context: layers.context, catalog: c, cells: layers.cells.features, fetchAsset,
      reset: () => popup?.remove(), fail });
  }
}
init().catch(fail);
