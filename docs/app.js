/* GridPop dashboard: one map of the 1 km layers (one layer, or the difference of two) and a province table.
   The numbers in the text were filled in by scripts/build_dashboard.py; this script
   draws the map from bundle/grid/*.u16.gz and the table from bundle/provinces.json.
   Grid codes per 1 km cell: 0 = nobody, 1 = fewer than 10 people, k >= 2 = (k - 1) x 10 people. */
(() => {
  "use strict";

  const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  const RAMP = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10].map((i) => css(`--d${i}`));
  const BREAKS = [10, 50, 100, 250, 500, 1000, 2500, 5000, 10000];   // people per 1 km cell
  const TICKS = [0, 2, 5, 8];                                          // the breaks the legend labels
  const LAYERS = {
    reg2019: { src: "registry", year: 2019, name: "Registry, December 2019", short: "Registry, Dec 2019", col: "reg2019" },
    reg2024: { src: "registry", year: 2024, name: "Registry, December 2024", short: "Registry, Dec 2024", col: "reg2024" },
    ucs2019: { src: "ucs", year: 2019, name: "UCS members, December 2019", short: "UCS members, Dec 2019", col: "ucs2019" },
    ucs2024: { src: "ucs", year: 2024, name: "UCS members, December 2024", short: "UCS members, Dec 2024", col: "ucs2024" },
    cen2025: { src: "census", year: 2025, name: "Census-adjusted, 2025", short: "Census-adjusted, 2025", col: "census2025" },
    wp2020: { src: "worldpop", year: 2020, name: "WorldPop 2020", short: "WorldPop 2020", col: "wp2020" },
    wp2025: { src: "worldpop", year: 2025, name: "WorldPop 2025", short: "WorldPop 2025", col: "wp2025" },
  };
  const ORDER = Object.keys(LAYERS);
  // Compare two: A - B per 1 km cell on a diverging scale, five classes per arm around a neutral band
  const DIV = ["B5", "B4", "B3", "B2", "B1", "0", "A1", "A2", "A3", "A4", "A5"].map((k) => css(`--dv${k}`));
  const WITHIN = 10;   // |A - B| under this shows as "within 10": the cells' rounding step (check_dashboard.py ties the two)
  const DBREAKS = [WITHIN, 50, 250, 1000, 5000];
  const PAIR_LINES = {
    "cen2025|wp2025": "Two estimates of where people live in 2025. Warm cells: the census-adjusted layer places more people there; cool cells: WorldPop does. Most of the land is warm, yet WorldPop's national total is higher: it places far more people in Bangkok and its suburbs (the cool cells), where each cell holds thousands, while the warm countryside differs mostly by tens of people per cell.",
    "reg2024|cen2025": "Registered here, living there. The census adjustment works province by province, so every cell in a province leans the same way: warm where more people are registered than live there, cool where more live there than are registered.",
    "reg2024|reg2019": "Five years of change in where registrants are placed. Warm cells: more people registered there in December 2024 than in December 2019; cool cells: fewer. Below the district both are model estimates, so read single cells with care.",
    "wp2025|wp2020": "WorldPop's 2025 estimate against its 2020 one. They are different releases built in different ways, so the colours mix real change with changes in method.",
  };
  const pairLine = (a, b) => PAIR_LINES[`${a}|${b}`] ||
    `Warm cells: more people in ${LAYERS[a].short} (A) than in ${LAYERS[b].short} (B); cool cells: more in B. Cells empty in both layers stay uncoloured. ` +
    "Colour shows the difference per cell, not how many people: a few city cells can outweigh large rural areas.";
  // short names in the form of the preset chips, for the status chip
  const TAG = { reg2019: "Registry 2019", reg2024: "Registry 2024", ucs2019: "UCS members 2019", ucs2024: "UCS members 2024",
    cen2025: "Census-adjusted 2025", wp2020: "WorldPop 2020", wp2025: "WorldPop 2025" };
  const THAILAND = [[5.6, 97.3], [20.5, 105.7]];
  const NARROW = window.matchMedia("(max-width: 900px)").matches;
  const TOUCH = window.matchMedia("(hover: none)").matches;
  const REDUCE = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  const fmt = (v, kind) => {
    if (v === null || v === undefined || Number.isNaN(v)) return "–";
    switch (kind) {
      case "int": return Math.round(v).toLocaleString("en-US");
      case "pct1": return `${v.toFixed(1)}%`;
      case "dec2": return v.toFixed(2);
      case "sint": { const r = Math.round(v); return r === 0 ? "0" : `${r > 0 ? "+" : "−"}${Math.abs(r).toLocaleString("en-US")}`; }
      case "m2": return `${(v / 1e6).toFixed(2)} million`;
      case "dm2": return Math.abs(v) < 1e6 ? fmt(v, "sint") : `${v > 0 ? "+" : "−"}${(Math.abs(v) / 1e6).toFixed(2)} million`;
      default: return String(v);
    }
  };
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const store = {
    get(k) { try { return localStorage.getItem(k); } catch { return null; } },
    set(k, v) { try { localStorage.setItem(k, v); } catch { /* private mode */ } },
  };

  /* ---------- parts that need no data: section links ---------- */
  const tocLinks = [...document.querySelectorAll(".toc a")];
  const sections = tocLinks.map((a) => document.querySelector(a.getAttribute("href")));
  let ticking = false;
  const markSection = () => {
    ticking = false;
    const line = window.innerHeight * 0.35;
    const tops = sections.map((s) => s.getBoundingClientRect().top);
    // the last section that has reached the line; sections side by side share it
    const best = Math.max(...tops.filter((t) => t <= line));
    tocLinks.forEach((a, i) => a.classList.toggle("on", Number.isFinite(best) && Math.abs(tops[i] - best) < 4));
  };
  window.addEventListener("scroll", () => { if (!ticking) { ticking = true; requestAnimationFrame(markSection); } }, { passive: true });

  // no-cache: revalidate, so a rebuilt bundle is never mixed with an old one
  const get = (p) => fetch(p, { cache: "no-cache" }).then((r) => { if (!r.ok) throw new Error(p); return r; });
  const getJSON = (p) => get(p).then((r) => r.json());
  async function getBytes(p) {
    let buf = await get(p).then((r) => r.arrayBuffer());
    const head = new Uint8Array(buf, 0, 2);
    if (head[0] === 0x1f && head[1] === 0x8b) {   // gzip, unless the server already undid it
      if (typeof DecompressionStream === "undefined") throw new Error("This browser cannot unpack the map data");
      buf = await new Response(new Blob([buf]).stream().pipeThrough(new DecompressionStream("gzip"))).arrayBuffer();
    }
    return buf;
  }

  const errorBox = document.getElementById("error");
  const fail = (err) => { errorBox.hidden = false; console.error(err); };

  Promise.all([getJSON("bundle/grid/meta.json"), getJSON("bundle/provinces.json"), getJSON("bundle/provinces.geojson")])
    .then(start).catch(fail);

  function start([meta, rows, geo]) {
    const N = meta.rows * meta.cols;
    const byCode = new Map(rows.map((r) => [r.code, r]));
    const provCodes = meta.province_codes;
    let provIdx = null;
    getBytes(meta.province_file).then((b) => { provIdx = new Uint8Array(b); }).catch(fail);

    /* ---------- layers in memory ---------- */
    const data = {};       // key -> { codes, levels: Map(f -> Uint8Array of classes) }
    const pending = {};
    const classOf = (v) => {
      if (v <= 0) return 0;
      let i = 0; while (i < BREAKS.length && v >= BREAKS[i]) i++;
      return i + 1;   // 1..10
    };
    const UNDER_AS = 5;   // "fewer than 10" counts as 5 in zoomed-out averages; Methods says so and check_dashboard.py ties the two
    const valueOf = (k) => (k === 0 ? 0 : k === 1 ? UNDER_AS : (k - 1) * meta.round_to);
    function load(key) {
      if (data[key]) return Promise.resolve(data[key]);
      if (pending[key]) return pending[key];
      const m = meta.layers[key];
      pending[key] = getBytes(m.file).then((buf) => {
        const codes = new Uint16Array(buf);
        if (codes.length !== N) throw new Error(`${key}: ${codes.length} cells, expected ${N}`);
        // the same checks the build recorded, so a broken download never shows as a thin map
        let cells = 0; let shown = 0;
        for (let i = 0; i < N; i++) { const c = codes[i]; if (c) { cells++; if (c > 1) shown += (c - 1) * meta.round_to; } }
        if (cells !== m.cells || shown !== m.shown_sum) throw new Error(`${key}: the map data did not unpack correctly`);
        data[key] = { codes, levels: new Map() };
        return data[key];
      });
      return pending[key];
    }
    // Classes at 1 km (f = 1) and averaged over f x f cells for zoomed-out views,
    // where a 1 km cell is smaller than a screen pixel.
    function levelClasses(d, f) {
      if (d.levels.has(f)) return d.levels.get(f);
      const R = Math.ceil(meta.rows / f); const C = Math.ceil(meta.cols / f);
      const out = new Uint8Array(R * C);
      if (f === 1) {
        for (let i = 0; i < N; i++) { const c = d.codes[i]; out[i] = c === 0 ? 0 : c === 1 ? 1 : classOf((c - 1) * meta.round_to); }
      } else {
        const sum = new Float32Array(R * C);
        for (let r = 0; r < meta.rows; r++) {
          const rr = ((r / f) | 0) * C; const base = r * meta.cols;
          for (let c = 0; c < meta.cols; c++) {
            const k = d.codes[base + c];
            if (k) sum[rr + ((c / f) | 0)] += valueOf(k);
          }
        }
        const area = f * f;
        for (let i = 0; i < R * C; i++) out[i] = sum[i] > 0 ? classOf(sum[i] / area) : 0;
      }
      d.levels.set(f, out);
      return out;
    }
    // Compare two: the class of A - B per cell (f = 1) or of the difference of the f x f block averages,
    // from the rounded codes only. 0 = empty in both (no colour), 1..11 = most in B .. within 10 .. most in A.
    const dclassOf = (dv) => {
      const m = Math.abs(dv); let s = 0;
      while (s < DBREAKS.length && m >= DBREAKS[s]) s++;
      return s === 0 ? 6 : dv > 0 ? 6 + s : 6 - s;
    };
    // A side as the page shows it: 0 (empty), "< 10" (counted as UNDER_AS, approximate) or rounded to
    // the nearest 10. The map's class and the tooltip both subtract these, so they never disagree.
    const asShown = (v) => (v <= 0 ? 0 : v < meta.round_to ? UNDER_AS : Math.round(v / meta.round_to) * meta.round_to);
    const dcache = new Map();
    function diffClasses(a, b, f) {
      const key = `${a}|${b}|${f}`;
      if (dcache.has(key)) return dcache.get(key);
      const A = data[a].codes; const B = data[b].codes;
      const R = Math.ceil(meta.rows / f); const C = Math.ceil(meta.cols / f);
      const out = new Uint8Array(R * C);
      if (f === 1) {
        for (let i = 0; i < N; i++) if (A[i] || B[i]) out[i] = dclassOf(valueOf(A[i]) - valueOf(B[i]));
      } else {
        const sa = new Float32Array(R * C); const sb = new Float32Array(R * C);
        for (let r = 0; r < meta.rows; r++) {
          const rr = ((r / f) | 0) * C; const base = r * meta.cols;
          for (let c = 0; c < meta.cols; c++) {
            const i = base + c;
            if (A[i]) sa[rr + ((c / f) | 0)] += valueOf(A[i]);
            if (B[i]) sb[rr + ((c / f) | 0)] += valueOf(B[i]);
          }
        }
        const area = f * f;
        for (let i = 0; i < R * C; i++) if (sa[i] > 0 || sb[i] > 0) out[i] = dclassOf(asShown(sa[i] / area) - asShown(sb[i] / area));
      }
      if (dcache.size >= 6) dcache.delete(dcache.keys().next().value);   // a few zoom levels of one or two pairs
      dcache.set(key, out);
      return out;
    }

    /* ---------- map ---------- */
    const DPR = Math.min(2, window.devicePixelRatio || 1);
    // cells averaged per side at a tile zoom: the fewest that make a block at least 1.2 screen pixels
    const factorAt = (z) => Math.max(1, Math.ceil(1.2 / (meta.block_deg * 256 * 2 ** z / 360 * DPR)));
    const map = L.map("map", {
      zoomControl: true, attributionControl: true, minZoom: 5, maxZoom: 12, zoomSnap: 0.25, zoomDelta: 0.5,
      scrollWheelZoom: false, dragging: !TOUCH, maxBounds: [[2, 93], [24, 110]], maxBoundsViscosity: 0.8,
    });
    map.attributionControl.setPrefix(false);
    const factorNow = () => factorAt(Math.round(map.getZoom()));
    // Fit Thailand, and fit again whenever the map box changes size (layout settling,
    // rotation), until the reader moves the map themselves
    let moved = false;
    const pad = NARROW ? [4, 4] : [8, 8];
    const fit = () => { map.invalidateSize(); map.fitBounds(THAILAND, { padding: pad }); };
    fit();
    let lastBox = ""; let fitTimer = null;
    new ResizeObserver(([e]) => {
      const box = `${Math.round(e.contentRect.width)}x${Math.round(e.contentRect.height)}`;
      if (box === lastBox || e.contentRect.height === 0) return;
      lastBox = box;
      clearTimeout(fitTimer);
      fitTimer = setTimeout(() => (moved ? map.invalidateSize() : fit()), 120);
    }).observe(document.getElementById("map"));
    ["mousedown", "wheel", "keydown"].forEach((ev) =>
      map.getContainer().addEventListener(ev, () => { moved = true; }, { passive: true }));
    // on touch, a one-finger page scroll that starts on the map is not a move; a pinch or a drag is
    map.getContainer().addEventListener("touchstart", (e) => { if (e.touches.length > 1 || map.dragging.enabled()) moved = true; }, { passive: true });

    // The page scrolls past the map, so the map never takes a gesture meant for the page.
    // Mouse: the wheel zooms only after a click on the map, and stops when the pointer leaves it;
    // the hint comes back with the pointer while the wheel is off.
    // Touch: one finger scrolls the page and a tap reads a cell; two fingers move and zoom the map.
    // "Move map" turns on one-finger dragging, which turns itself off again when the map is half
    // off screen or after 20 s without a touch on it, so the page is never left stuck.
    const stMain = document.getElementById("st-main");
    const stHint = document.getElementById("st-hint");
    const HINT = TOUCH ? "Two fingers move the map; tap a cell to read it" : "Click the map to zoom with the wheel";
    let statusText = "Loading the map…"; let statusRound = false;
    const renderStatus = () => {
      stMain.innerHTML = `<span class="st-layer">${esc(statusText)}</span>` + (statusRound ? `<span class="st-round"> · rounded to the nearest 10</span>` : "");
    };
    const setHint = (h) => { stHint.textContent = h; stHint.hidden = !h; };
    setHint(HINT);
    if (!TOUCH) {
      map.on("click focus", () => { map.scrollWheelZoom.enable(); setHint(""); });
      map.getContainer().addEventListener("mouseleave", () => map.scrollWheelZoom.disable());
      map.getContainer().addEventListener("mouseenter", () => { if (!map.scrollWheelZoom.enabled()) setHint(HINT); });
    }

    const Home = L.Control.extend({
      options: { position: "topleft" },
      onAdd() {
        const box = L.DomUtil.create("div", "leaflet-bar home-ctl");
        const b = L.DomUtil.create("button", "", box);
        b.type = "button"; b.textContent = "Whole country";
        L.DomEvent.disableClickPropagation(box);
        L.DomEvent.on(b, "click", () => { moved = false; map.invalidateSize(); map.fitBounds(THAILAND, { padding: pad, animate: !REDUCE }); });
        return box;
      },
    });
    new Home().addTo(map);
    if (TOUCH) {
      let idle = null;
      let moveBtn = null;
      const setDrag = (on) => {
        if (on) map.dragging.enable(); else map.dragging.disable();
        moveBtn.setAttribute("aria-pressed", String(on));
        moveBtn.textContent = on ? "Done moving" : "Move map";
        setHint(on ? "One finger moves the map; tap Done moving to scroll the page" : HINT);
        clearTimeout(idle);
        if (on) idle = setTimeout(() => setDrag(false), 20000);
      };
      const Move = L.Control.extend({
        options: { position: "topleft" },
        onAdd() {
          const box = L.DomUtil.create("div", "leaflet-bar home-ctl move-ctl");
          moveBtn = L.DomUtil.create("button", "", box);
          moveBtn.type = "button"; moveBtn.textContent = "Move map"; moveBtn.setAttribute("aria-pressed", "false");
          L.DomEvent.disableClickPropagation(box);
          L.DomEvent.on(moveBtn, "click", () => setDrag(!map.dragging.enabled()));
          return box;
        },
      });
      new Move().addTo(map);
      ["touchstart", "touchend"].forEach((ev) => map.getContainer().addEventListener(ev, () => {
        if (map.dragging.enabled()) { clearTimeout(idle); idle = setTimeout(() => setDrag(false), 20000); }
      }, { passive: true }));
      new IntersectionObserver(([e]) => { if (e.intersectionRatio < 0.5 && map.dragging.enabled()) setDrag(false); },
        { threshold: [0, 0.5, 1] }).observe(map.getContainer());
    }
    L.control.scale({ metric: true, imperial: false, position: "bottomleft", maxWidth: 110 }).addTo(map);

    map.createPane("land").style.zIndex = 150;
    map.createPane("cells").style.zIndex = 250;
    map.createPane("borders").style.zIndex = 450;
    map.getPane("borders").style.pointerEvents = "none";
    const canvas = L.canvas({ padding: 0.3, pane: "borders" });
    L.geoJSON(geo, { pane: "land", interactive: false, style: { stroke: false, fillColor: css("--land"), fillOpacity: 1 } }).addTo(map);
    L.geoJSON(geo, {
      renderer: canvas, interactive: false, attribution: "Boundaries OCHA/RTSD via HDX · WorldPop CC BY 4.0",
      style: { color: css("--border"), weight: 0.8, fill: false },
    }).addTo(map);
    // the selected province: a light line on a dark casing, so it reads on every colour class
    const selCase = L.geoJSON(null, { renderer: canvas, interactive: false, style: { color: css("--bg"), weight: 5, opacity: 0.9, fill: false } }).addTo(map);
    const selLayer = L.geoJSON(null, { renderer: canvas, interactive: false, style: { color: css("--text"), weight: 2, fill: false } }).addTo(map);

    let current = store.get("gridpop-layer");
    if (!LAYERS[current]) current = "reg2024";
    // the map mode and the pair being compared are remembered like the layer
    let mode = store.get("gridpop-mode") === "compare" ? "compare" : "one";
    let pair = (store.get("gridpop-pair") || "").split("|");
    if (!(LAYERS[pair[0]] && LAYERS[pair[1]] && pair[0] !== pair[1])) pair = ["cen2025", "wp2025"];
    const cmpOn = () => mode === "compare";
    const toRGB = (h) => { const n = parseInt(h.slice(1), 16); return [(n >> 16) & 255, (n >> 8) & 255, n & 255]; };
    const rgba = RAMP.map(toRGB);
    const drgba = DIV.map(toRGB);
    // Each tile is drawn one pixel wider and taller than its slot and overlaps its neighbour,
    // so no hairline seams show between tiles at fractional zooms
    const Cells = L.GridLayer.extend({
      createTile(coords) {
        const tile = document.createElement("canvas");
        const s = this.getTileSize();
        tile.width = (s.x + 1) * DPR; tile.height = (s.y + 1) * DPR;
        drawTile(tile, coords);
        return tile;
      },
      _initTile(tile) {
        L.GridLayer.prototype._initTile.call(this, tile);
        const s = this.getTileSize();
        tile.style.width = `${s.x + 1}px`; tile.style.height = `${s.y + 1}px`;
      },
    });
    function drawTile(tile, coords) {
      const cmp = cmpOn();
      const d = data[cmp ? pair[0] : current];
      if (!d || (cmp && !data[pair[1]])) return;
      const z = coords.z; const scale = 256 * 2 ** z;
      const W = tile.width; const H = tile.height;
      const f = factorAt(z);
      const cls = cmp ? diffClasses(pair[0], pair[1], f) : levelClasses(d, f);
      const pal = cmp ? drgba : rgba;
      const C = Math.ceil(meta.cols / f); const R = Math.ceil(meta.rows / f);
      const step = meta.block_deg * f;
      const colOf = new Int32Array(W); const rowOf = new Int32Array(H);
      for (let x = 0; x < W; x++) {
        const lon = ((coords.x * 256 + (x + 0.5) / DPR) / scale) * 360 - 180;
        const c = Math.floor((lon - meta.lon0) / step); colOf[x] = c >= 0 && c < C ? c : -1;
      }
      for (let y = 0; y < H; y++) {
        const n = Math.PI - (2 * Math.PI * (coords.y * 256 + (y + 0.5) / DPR)) / scale;
        const lat = (180 / Math.PI) * Math.atan(Math.sinh(n));
        const r = Math.floor((meta.lat0 - lat) / step); rowOf[y] = r >= 0 && r < R ? r : -1;
      }
      const g = tile.getContext("2d");
      const img = g.createImageData(W, H); const px = img.data;
      for (let y = 0; y < H; y++) {
        const r = rowOf[y]; if (r < 0) continue;
        const base = r * C; let o = y * W * 4;
        for (let x = 0; x < W; x++, o += 4) {
          const c = colOf[x]; if (c < 0) continue;
          const k = cls[base + c]; if (!k) continue;
          const col = pal[k - 1]; px[o] = col[0]; px[o + 1] = col[1]; px[o + 2] = col[2]; px[o + 3] = 255;
        }
      }
      g.putImageData(img, 0, 0);
    }
    const cells = new Cells({ pane: "cells", className: "gridpop-tiles", updateWhenZooming: false, keepBuffer: 1 }).addTo(map);

    /* ---------- legend, on the map ---------- */
    // Swatches name their range; tick labels sit on the class boundaries. The title says when
    // the zoom averages cells.
    const n = (v) => v.toLocaleString("en-US");
    const ranges = RAMP.map((_, i) => (i === 0 ? "Fewer than 10 people" : i === RAMP.length - 1 ? `${n(BREAKS[i - 1])} people or more`
      : `${n(BREAKS[i - 1])}–${n(BREAKS[i] - 1)} people`));
    const legend = document.getElementById("legend");
    let legendShort = false;
    // compare: each swatch names its range; ticks on the arms' boundaries; the two ends name A and B
    const dranges = DIV.map((_, i) => {
      const s = Math.abs(i - 5); if (s === 0) return `A and B within ${WITHIN} people of each other`;
      const side = i > 5 ? "A" : "B";
      return s === DBREAKS.length ? `${n(DBREAKS[s - 1])} or more people more in ${side}` : `${n(DBREAKS[s - 1])}–${n(DBREAKS[s] - 1)} people more in ${side}`;
    });
    const DTICKS = [[1, n(DBREAKS[4])], [3, n(DBREAKS[2])], [5.5, `±${WITHIN}`], [8, n(DBREAKS[2])], [10, n(DBREAKS[4])]];
    function renderLegend() {
      const f = factorNow();
      const wp = LAYERS[current].src === "worldpop";
      const avg = f > 1 ? `<span class="avg">averaged over ${f} × ${f} km at this zoom</span>` : "";
      const toggle = `<button class="lg-toggle" type="button" aria-expanded="${!legendShort}" aria-label="${legendShort ? "Show the whole legend" : "Shorten the legend"}">${legendShort ? "+" : "−"}</button>`;
      legend.classList.toggle("short", legendShort);
      if (cmpOn()) {
        const [a, b] = pair;
        legend.innerHTML = toggle +
          `<div class="ttl" id="legend-ttl">A − B, people per 1 km cell${avg}</div>` +
          `<div class="scale-box"><div class="ramp dv" role="list" aria-labelledby="legend-ttl">${DIV.map((c, i) =>
            `<span role="listitem" title="${dranges[i]}" aria-label="${dranges[i]}" style="background:${c}"></span>`).join("")}</div>` +
          `<div class="ticks" aria-hidden="true">${DTICKS.map(([at, t]) => `<span style="left:${(at / DIV.length) * 100}%">${t}</span>`).join("")}</div>` +
          `<div class="ends"><span class="end-b">More in B<br><b>${esc(LAYERS[b].short)}</b></span><span class="end-a">More in A<br><b>${esc(LAYERS[a].short)}</b></span></div></div>` +
          `<div class="row"><span class="sw none"></span>Empty in both layers</div>` +
          `<div class="note">From the cells rounded to the nearest 10; differences under ${WITHIN} show as within ${WITHIN}.</div>`;
        return;
      }
      legend.innerHTML = toggle +
        `<div class="ttl" id="legend-ttl">People per 1 km cell${avg}</div>` +
        `<div class="scale-box"><div class="ramp" role="list" aria-labelledby="legend-ttl">${RAMP.map((c, i) =>
          `<span role="listitem" title="${ranges[i]}" aria-label="${ranges[i]}" style="background:${c}"></span>`).join("")}</div>` +
        `<div class="ticks" aria-hidden="true">${TICKS.map((i) => `<span style="left:${((i + 1) / RAMP.length) * 100}%">${n(BREAKS[i])}</span>`).join("")}</div></div>` +
        `<div class="row"><span class="sw none"></span>${wp ? "No one estimated" : "No buildings, or no one counted"}</div>` +
        `<div class="note">Each 1 km cell rounded to the nearest 10 people.</div>`;
    }
    map.on("zoomend", renderLegend);
    legend.addEventListener("click", (e) => {
      if (!e.target.closest(".lg-toggle")) return;
      legendShort = !legendShort; renderLegend();
      legend.querySelector(".lg-toggle").focus();
    });
    L.DomEvent.disableClickPropagation(legend);

    /* ---------- picker: one layer (the radio list, or the select on narrow screens) or two to compare ---------- */
    const radios = [...document.querySelectorAll('#layer-list input[name="layer"]')];
    const layerSelect = document.getElementById("layer-select");
    const cards = [...document.querySelectorAll(".layer-card[data-layer]")];
    const cmpCard = document.getElementById("cmp-card");
    const modeBtns = [...document.querySelectorAll("#mode-seg button")];
    const layerList = document.getElementById("layer-list");
    const pickOne = document.getElementById("pick-one");
    const cmpCtl = document.getElementById("cmp-ctl");
    const selA = document.getElementById("cmp-a"); const selB = document.getElementById("cmp-b");
    const presetBtns = [...document.querySelectorAll("#presets button")];
    // one set of mode and compare controls: in the side panel on wide screens, above the map on narrow ones
    const narrowMq = window.matchMedia("(max-width: 900px)");
    const place = () => {
      const narrow = narrowMq.matches;
      document.getElementById(narrow ? "mode-slot-pick" : "mode-slot-side").append(document.getElementById("mode-seg"));
      document.getElementById(narrow ? "cmp-slot-pick" : "cmp-slot-side").append(cmpCtl);
      // an emptied slot takes no room (the side panel spaces its children with a gap)
      ["mode-slot-side", "mode-slot-pick", "cmp-slot-side", "cmp-slot-pick"].forEach((id) => {
        const el = document.getElementById(id); el.hidden = !el.children.length;
      });
    };
    narrowMq.addEventListener("change", place);
    place();
    // on narrow screens the list is hidden: each card repeats its source's "use it for" line
    cards.forEach((c) => {
      const r = radios.find((x) => x.value === c.dataset.layer);
      const use = r && r.closest(".lgrp").querySelector(".lgrp-use");
      if (use) { const p = document.createElement("p"); p.className = "layer-use"; p.textContent = use.textContent; c.querySelector(".layer-total").after(p); }
    });
    function renderCmpCard() {
      const [a, b] = pair; const ta = meta.layers[a].total; const tb = meta.layers[b].total;   // = the facts {key}_placed (checked)
      document.getElementById("cmp-dl").innerHTML =
        `<dt><span class="ab-key ab-a">A</span>${LAYERS[a].short}</dt><dd>${fmt(ta, "m2")}</dd>` +
        `<dt><span class="ab-key ab-b">B</span>${LAYERS[b].short}</dt><dd>${fmt(tb, "m2")}</dd>` +
        `<dt class="diff">A − B</dt><dd class="big">${fmt(ta - tb, "dm2")}</dd>`;
      document.getElementById("cmp-fold").innerHTML = `All Thailand, A − B: <b>${fmt(ta - tb, "dm2")}</b>`;
      document.getElementById("cmp-line").textContent = pairLine(a, b);
    }
    let loadToken = 0; let wasCmp = null;
    // Everything that depends on the mode, the layer or the pair
    function refresh() {
      const cmp = cmpOn(); const [a, b] = pair;
      modeBtns.forEach((x) => x.setAttribute("aria-pressed", String(x.dataset.mode === mode)));
      layerList.hidden = cmp; pickOne.hidden = cmp; cmpCtl.hidden = !cmp;
      cards.forEach((c) => { c.hidden = cmp || c.dataset.layer !== current; });
      cmpCard.hidden = !cmp;
      if (cmp) renderCmpCard();
      map.getContainer().setAttribute("aria-label", cmp ? `Map of ${LAYERS[a].name} minus ${LAYERS[b].name}, per 1 km cell`
        : "Map of the selected population layer at 1 km");
      // the difference of the two whole numbers the table shows, so a row always adds up
      rows.forEach((r) => { r._diff = cmp ? Math.round(r[LAYERS[a].col]) - Math.round(r[LAYERS[b].col]) : undefined; });
      viewBtns.find((x) => x.dataset.view === "ab").hidden = !cmp;
      if (cmp && !wasCmp) view = "ab";
      if (!cmp && view === "ab") view = "now";
      wasCmp = cmp;
      if (sortKey !== "name" && !viewCols().some(([k]) => k === sortKey)) { sortKey = "name"; sortDir = 1; }
      markView();
      renderHead(); renderBody();
      renderProvCard(); renderLayerBox(); renderLegend();
      const keys = cmp ? [a, b] : [current];
      const label = cmp ? `${TAG[a]} − ${TAG[b]}` : LAYERS[current].name;
      statusText = `Loading ${label}…`; statusRound = false; renderStatus();
      const token = ++loadToken;
      Promise.all(keys.map(load)).then(() => {
        if (token !== loadToken) return;
        cells.redraw();
        statusText = label; statusRound = true; renderStatus();
        // the other layers next, for the tooltip
        ORDER.filter((k) => !data[k]).reduce((p, k) => p.then(() => load(k)), Promise.resolve()).catch(fail);
      }).catch(fail);
    }
    function setLayer(key) {
      current = key; store.set("gridpop-layer", key);
      radios.forEach((r) => { r.checked = r.value === key; });
      layerSelect.value = key;
      refresh();
    }
    function setMode(m) { mode = m; store.set("gridpop-mode", m); refresh(); }
    function markPair() {
      selA.value = pair[0]; selB.value = pair[1];
      presetBtns.forEach((x) => x.setAttribute("aria-pressed", String(x.dataset.a === pair[0] && x.dataset.b === pair[1])));
      const on = presetBtns.find((x) => x.getAttribute("aria-pressed") === "true");
      const row = on && on.parentElement;
      if (row && row.scrollWidth > row.clientWidth) {
        const br = on.getBoundingClientRect(); const rr = row.getBoundingClientRect();
        row.scrollLeft += (br.left - rr.left) - (rr.width - br.width) / 2;
      }
    }
    function setPair(a, b, m = mode) {
      pair = [a, b]; store.set("gridpop-pair", `${a}|${b}`);
      mode = m; store.set("gridpop-mode", m);
      markPair(); dcache.clear(); refresh();
    }
    document.getElementById("kpi-compare").addEventListener("click", (e) => {
      e.preventDefault();
      setPair("reg2024", "cen2025", "compare");
      document.querySelector(".explorer").scrollIntoView({ behavior: REDUCE ? "auto" : "smooth" });
      markPair();   // once the controls are in view, show the pressed preset
    });
    radios.forEach((r) => r.addEventListener("change", () => { if (r.checked) setLayer(r.value); }));
    layerSelect.addEventListener("change", () => setLayer(layerSelect.value));
    modeBtns.forEach((x) => x.addEventListener("click", () => { if (x.dataset.mode !== mode) setMode(x.dataset.mode); }));
    presetBtns.forEach((x) => x.addEventListener("click", () => setPair(x.dataset.a, x.dataset.b)));
    // choosing for A the layer that is B (or the reverse) swaps the two
    selA.addEventListener("change", () => { const a = selA.value; setPair(a, a === pair[1] ? pair[0] : pair[1]); });
    selB.addEventListener("change", () => { const b = selB.value; setPair(b === pair[0] ? pair[1] : pair[0], b); });
    document.getElementById("cmp-swap").addEventListener("click", () => setPair(pair[1], pair[0]));

    /* ---------- tooltip ---------- */
    const tip = document.getElementById("tip");
    let tipTimer = null;
    const rowCol = (latlng) => {
      const r = Math.floor((meta.lat0 - latlng.lat) / meta.block_deg);
      const c = Math.floor((latlng.lng - meta.lon0) / meta.block_deg);
      return r >= 0 && r < meta.rows && c >= 0 && c < meta.cols ? [r, c] : null;
    };
    const shown = (code) => (code === undefined ? "…" : code === 0 ? "–" : code === 1 ? "< 10" : fmt((code - 1) * meta.round_to, "int"));
    // a zoomed-out block: the average per 1 km cell of the rounded cells, rounded to the nearest 10 again
    const shownAvg = (v) => (v === undefined ? "…" : v <= 0 ? "–" : v < meta.round_to ? "< 10" : fmt(Math.round(v / meta.round_to) * meta.round_to, "int"));
    // A - B of the two values as shown: exact when both are rounded counts; "about" when one side is
    // "< 10" (counted as 5); under 10 either way it is "within 10"
    const diffText = (dv, approx) => (dv === undefined ? "…" : Math.abs(dv) < WITHIN ? `within ${WITHIN}`
      : `${approx ? "about " : ""}${fmt(dv, "sint")}`);
    const abKey = (k) => (!cmpOn() ? "" : k === pair[0] ? `<span class="ab-key ab-a">A</span>` : k === pair[1] ? `<span class="ab-key ab-b">B</span>` : "");
    function blockAvg(d, r0, c0, f) {
      let sum = 0;
      const r1 = Math.min(meta.rows, r0 + f); const c1 = Math.min(meta.cols, c0 + f);
      for (let r = r0; r < r1; r++) { const base = r * meta.cols; for (let c = c0; c < c1; c++) sum += valueOf(d.codes[base + c]); }
      return sum / (f * f);
    }
    const provAt = (i) => (provIdx && provIdx[i] ? byCode.get(provCodes[provIdx[i] - 1]) : null);
    function showTip(latlng, e) {
      const rc = rowCol(latlng);
      if (!rc) { tip.hidden = true; return; }
      const [r, c] = rc; const i = r * meta.cols + c;
      const f = factorNow();
      let vals; let nums; let sub;
      if (f === 1) {
        const codes = ORDER.map((k) => (data[k] ? data[k].codes[i] : undefined));
        if (!codes.some((v) => v)) { tip.hidden = true; return; }
        nums = codes.map((k) => (k === undefined ? undefined : valueOf(k)));
        vals = codes.map(shown);
        sub = "People in this 1 km cell";
      } else {
        const r0 = Math.floor(r / f) * f; const c0 = Math.floor(c / f) * f;
        nums = ORDER.map((k) => (data[k] ? blockAvg(data[k], r0, c0, f) : undefined));
        if (!nums.some((v) => v > 0)) { tip.hidden = true; return; }
        vals = nums.map(shownAvg);
        sub = `Average per 1 km cell in this ${f} × ${f} km block`;
      }
      // the heading names the province of the cell under the pointer, the one a click selects;
      // zoomed out, the tooltip says when the averaged block reaches into another province
      const p = provAt(i);
      if (f > 1 && provIdx) {
        const r0 = Math.floor(r / f) * f; const c0 = Math.floor(c / f) * f;
        const seen = new Set();
        for (let rr = r0; rr < Math.min(meta.rows, r0 + f); rr++) {
          for (let cc = c0; cc < Math.min(meta.cols, c0 + f); cc++) { const k = provIdx[rr * meta.cols + cc]; if (k) seen.add(k); }
        }
        if (seen.size > 1) sub += ", which crosses a province border";
      }
      const trow = (k, cls) => `<tr class="${cls}"><td>${abKey(k)}${LAYERS[k].name}</td><td>${vals[ORDER.indexOf(k)]}</td></tr>`;
      let body;
      if (cmpOn()) {
        // A, B and A - B on top, then the other layers
        const [a, b] = pair; const na = nums[ORDER.indexOf(a)]; const nb = nums[ORDER.indexOf(b)];
        const dv = na === undefined || nb === undefined ? undefined : asShown(na) - asShown(nb);
        const approx = (na > 0 && na < meta.round_to) || (nb > 0 && nb < meta.round_to);
        body = trow(a, "on") + trow(b, "on") +
          `<tr class="diff"><td>A − B</td><td>${!na && !nb && dv !== undefined ? "empty in both" : diffText(dv, approx)}</td></tr>` +
          ORDER.filter((k) => k !== a && k !== b).map((k, n) => trow(k, n === 0 ? "rest" : "")).join("");
      } else body = ORDER.map((k) => trow(k, k === current ? "on" : "")).join("");
      tip.innerHTML = `<div class="t-head">${p ? esc(p.name) : "Outside the province boundaries"}</div>` +
        `<div class="t-sub">${sub}</div><table>${body}</table>` +
        (f > 1 ? `<div class="t-foot">Zoom in to read single cells.</div>` : "");
      tip.hidden = false;
      const x = Math.min(e.clientX + 14, window.innerWidth - tip.offsetWidth - 8);
      const y = Math.min(e.clientY + 14, window.innerHeight - tip.offsetHeight - 8);
      tip.style.left = `${Math.max(8, x)}px`; tip.style.top = `${Math.max(8, y)}px`;
      clearTimeout(tipTimer);
      if (TOUCH) tipTimer = setTimeout(() => { tip.hidden = true; }, 4000);
    }
    let raf = 0;
    map.on("mousemove", (e) => {
      if (TOUCH) return;
      cancelAnimationFrame(raf);
      raf = requestAnimationFrame(() => showTip(e.latlng, e.originalEvent));
    });
    map.on("mouseout", () => { tip.hidden = true; });
    map.on("movestart zoomstart", () => { if (!TOUCH) tip.hidden = true; });

    /* ---------- province selection ---------- */
    let selected = null;
    let moreOpen = false;
    const side = document.getElementById("side");
    const card = document.getElementById("prov-card");
    const empty = document.getElementById("prov-empty");
    const layerBox = document.getElementById("layer-cards");
    const moreBtn = document.getElementById("layer-more-btn");
    const geoBy = new Map(geo.features.map((f) => [f.properties.ADM1_PCODE.slice(2), f]));
    if (TOUCH) empty.textContent = "Tap the map or a table row to see a province.";
    function renderProvCard() {
      card.hidden = !selected; empty.hidden = !!selected;
      if (!selected) return;
      const p = byCode.get(selected);
      document.getElementById("prov-name").textContent = p.name;
      const line = (label, v, kind, cls) => `<dt${cls ? ` class="${cls}"` : ""}>${label}</dt><dd>${fmt(v, kind)}</dd>`;
      const cmp = cmpOn();
      document.getElementById("prov-dl").innerHTML = ORDER.map((k) => line(`${abKey(k)}${LAYERS[k].short}`, p[LAYERS[k].col], "int",
        (cmp ? k === pair[0] || k === pair[1] : k === current) ? "on" : "")).join("") +
        (cmp ? line("A − B", Math.round(p[LAYERS[pair[0]].col]) - Math.round(p[LAYERS[pair[1]].col]), "sint", "sep on") : "") +
        line("Census / registry", p.factor, "dec2", "sep") +
        line("Within 2 km of a primary care unit, census-adjusted", p.access2_cen2025, "pct1", "wrap");
    }
    // With a province selected, the layer card folds to its title and total
    function renderLayerBox() {
      const folded = !!selected && !moreOpen;
      layerBox.classList.toggle("collapsed", folded);
      moreBtn.hidden = !selected;
      moreBtn.setAttribute("aria-expanded", String(!folded));
      moreBtn.innerHTML = `${folded ? "More" : "Less"}<span class="visually-hidden"> about this layer</span>`;
    }
    moreBtn.addEventListener("click", () => { moreOpen = !moreOpen; renderLayerBox(); });
    // keep the card in view inside the side panel's own scroll (wide screens)
    function revealCard() {
      if (side.scrollHeight <= side.clientHeight + 1) return;
      const top = card.offsetTop - 12; const bottom = card.offsetTop + card.offsetHeight + 12;
      if (top < side.scrollTop) side.scrollTop = top;
      else if (bottom > side.scrollTop + side.clientHeight) side.scrollTop = Math.min(top, bottom - side.clientHeight);
    }
    function select(code, { fly = false } = {}) {
      if (code !== selected) moreOpen = false;
      selected = code;
      selCase.clearLayers(); selLayer.clearLayers();
      if (code) { selCase.addData(geoBy.get(code)); selLayer.addData(geoBy.get(code)); }
      renderProvCard(); renderLayerBox();
      tbody.querySelectorAll("tr[data-code]").forEach((tr) => tr.classList.toggle("sel", tr.dataset.code === code));
      if (code) {
        revealCard();
        if (!legendShort && !NARROW) { legendShort = true; renderLegend(); }
        if (fly) { moved = true; map.flyToBounds(selLayer.getBounds(), { padding: [20, 20], duration: REDUCE ? 0 : 0.6 }); }
      }
    }
    document.getElementById("prov-clear").addEventListener("click", () => { select(null); map.getContainer().focus({ preventScroll: true }); });
    map.on("click", (e) => {
      const rc = rowCol(e.latlng);
      if (TOUCH) showTip(e.latlng, e.originalEvent);
      const p = rc ? provAt(rc[0] * meta.cols + rc[1]) : null;
      if (p) {
        select(p.code);
        const tr = tbody.querySelector(`tr[data-code="${p.code}"]`);
        if (tr) { wrap.scrollTop = tr.offsetTop - wrap.clientHeight / 2; rove(tr); }
      }
    });

    /* ---------- province table ---------- */
    const VIEWS = {
      now: { note: "People placed in each province. UCS members: members of the Universal Coverage Scheme (the gold card). Census: 1 April 2025, by usual residence; the census-adjusted layer matches it in every province.",
        cols: [["reg2024", "Registry, Dec 2024", "int"], ["ucs2024", "UCS members, Dec 2024", "int"], ["census2025", "Census, Apr 2025", "int", "= census-adjusted layer"],
          ["factor", "Census / registry", "dec2"], ["wp2025", "WorldPop 2025", "int"]] },
      y2019: { note: "People placed in each province, December 2019 registry, beside WorldPop 2020. UCS members: members of the Universal Coverage Scheme (the gold card).",
        cols: [["reg2019", "Registry, Dec 2019", "int"], ["ucs2019", "UCS members, Dec 2019", "int"], ["wp2020", "WorldPop 2020", "int"]] },
      ab: { note: "The two layers on the map, province by province, and their difference. Province totals are not rounded; the map's cells are. The last row adds up the provinces; for WorldPop that is a little less than the layer's national total in the compare card.", cols: [] },
      access: { note: "Share of people within 2 km, in a straight line, of a public primary care unit (NHSO class P, 2026 registry), under each layer.",
        cols: [["access2_reg2024", "Registry, Dec 2024", "pct1"], ["access2_ucs2024", "UCS members, Dec 2024", "pct1"], ["access2_cen2025", "Census-adjusted, 2025", "pct1"],
          ["access2_wp2020", "WorldPop 2020", "pct1"], ["access2_wp2025", "WorldPop 2025", "pct1"]] },
    };
    const LAYER_COL = { reg2019: ["reg2019"], reg2024: ["reg2024", "access2_reg2024"], ucs2019: ["ucs2019"], ucs2024: ["ucs2024", "access2_ucs2024"],
      cen2025: ["census2025", "access2_cen2025"], wp2020: ["wp2020", "access2_wp2020"], wp2025: ["wp2025", "access2_wp2025"] };
    const table = document.getElementById("prov-table");
    const thead = table.tHead; const tbody = table.tBodies[0];
    const wrap = table.closest(".table-wrap");
    const frame = document.getElementById("table-frame");
    const filter = document.getElementById("prov-filter");
    const viewBtns = [...document.querySelectorAll("#view-seg button")];
    let view = "now"; let sortKey = "name"; let sortDir = 1;
    // the sort mark stays on the label's last line, and is hidden from screen readers (aria-sort says it)
    const headLabel = (label, k) => `${esc(label).replace(/ (?=\S+$)/, " ")} <span class="sort" aria-hidden="true">${
      sortKey === k ? (sortDir > 0 ? "↑" : "↓") : "↕"}</span>`;
    const ariaSort = (k) => (sortKey === k ? (sortDir > 0 ? "ascending" : "descending") : "none");
    // the columns of a view; "A vs B" follows the pair: A, B and A - B
    const viewCols = () => (view !== "ab" ? VIEWS[view].cols
      : [[LAYERS[pair[0]].col, LAYERS[pair[0]].short, "int"], [LAYERS[pair[1]].col, LAYERS[pair[1]].short, "int"], ["_diff", "A − B", "sint"]]);
    const markView = () => viewBtns.forEach((x) => x.setAttribute("aria-pressed", String(x.dataset.view === view)));
    const colKey = (k) => {   // "A", "B" or "" for a table column while comparing
      if (!cmpOn()) return "";
      return LAYER_COL[pair[0]].includes(k) ? "a" : LAYER_COL[pair[1]].includes(k) ? "b" : "";
    };
    function renderHead() {
      const v = VIEWS[view]; const cols = viewCols();
      const key = (k) => { const t = colKey(k); return t ? `<span class="ab-key ab-${t}">${t.toUpperCase()}</span>` : ""; };
      thead.innerHTML = `<tr><th scope="col" aria-sort="${ariaSort("name")}" data-k="name"><button type="button">${headLabel("Province", "name")}</button></th>` +
        cols.map(([k, label, , sub]) => `<th scope="col" data-k="${k}" aria-sort="${ariaSort(k)}"><button type="button">${key(k)}${headLabel(label, k)}${
          sub ? `<span class="th-sub">${esc(sub)}</span>` : ""}</button></th>`).join("") + "</tr>";
      thead.querySelectorAll("th").forEach((th) => th.querySelector("button").addEventListener("click", () => {
        const k = th.dataset.k;
        if (sortKey === k) sortDir = -sortDir; else { sortKey = k; sortDir = k === "name" ? 1 : -1; }
        renderHead(); renderBody();
        thead.querySelector(`th[data-k="${k}"] button`).focus();
      }));
      document.getElementById("table-note").textContent = v.note +
        (cmpOn() && view !== "ab" ? " Columns marked A and B are the two layers on the map; the A vs B view sets them side by side." : "");
      table.tFoot.querySelectorAll("tr").forEach((tr) => { tr.hidden = tr.dataset.view !== view; });
      if (view === "ab") {
        // the footer adds the whole numbers in the rows, so A - B is the difference of the two figures beside it
        const ka = LAYERS[pair[0]].col; const kb = LAYERS[pair[1]].col;
        const sa = rows.reduce((t, r) => t + Math.round(r[ka]), 0); const sb = rows.reduce((t, r) => t + Math.round(r[kb]), 0);
        document.getElementById("foot-a").textContent = fmt(sa, "int");
        document.getElementById("foot-b").textContent = fmt(sb, "int");
        document.getElementById("foot-d").textContent = fmt(sa - sb, "sint");
      }
      markColumn();
    }
    function renderBody() {
      const cols = viewCols(); const q = filter.value.trim().toLowerCase();
      const list = rows.filter((r) => !q || r.name.toLowerCase().includes(q))
        .sort((a, b) => (sortKey === "name" ? a.name.localeCompare(b.name) : a[sortKey] - b[sortKey]) * sortDir);
      tbody.innerHTML = list.length
        ? list.map((r) => `<tr data-code="${r.code}" tabindex="-1" class="${r.code === selected ? "sel" : ""}"><th scope="row">${esc(r.name)}</th>` +
          cols.map(([k, , kind]) => `<td>${fmt(r[k], kind)}</td>`).join("") + "</tr>").join("")
        : `<tr class="empty"><td colspan="${cols.length + 1}">No province matches “${esc(filter.value.trim())}”.</td></tr>`;
      // one tab stop for the whole table body: the selected row, else the first
      rove(tbody.querySelector("tr.sel") || tbody.querySelector("tr[data-code]"));
      markColumn();
      fade();
    }
    function rove(tr) {
      if (!tr) return;
      tbody.querySelectorAll('tr[tabindex="0"]').forEach((x) => { if (x !== tr) x.tabIndex = -1; });
      tr.tabIndex = 0;
    }
    function markColumn() {
      if (!thead.rows.length) return;
      const on = cmpOn() ? [] : LAYER_COL[current] || [];
      thead.querySelectorAll("th").forEach((th) => {
        const k = th.dataset.k; const t = k === "_diff" ? "AB" : colKey(k).toUpperCase();
        th.classList.toggle("layer-on", on.includes(k));
        if (t) th.dataset.ab = t; else delete th.dataset.ab;
      });
    }
    const fade = () => frame.classList.toggle("more-right", wrap.scrollLeft < wrap.scrollWidth - wrap.clientWidth - 2);
    wrap.addEventListener("scroll", fade, { passive: true });
    new ResizeObserver(fade).observe(wrap);
    const pick = (tr) => {
      select(tr.dataset.code, { fly: true });
      // to the map and the side panel themselves, so the whole explorer is in view
      document.querySelector(".explorer").scrollIntoView({ behavior: REDUCE ? "auto" : "smooth" });
      card.focus({ preventScroll: true });
    };
    tbody.addEventListener("click", (e) => { const tr = e.target.closest("tr[data-code]"); if (tr) { rove(tr); pick(tr); } });
    tbody.addEventListener("focusin", (e) => { const tr = e.target.closest("tr[data-code]"); if (tr) rove(tr); });
    tbody.addEventListener("keydown", (e) => {
      const tr = e.target.closest("tr[data-code]"); if (!tr) return;
      if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pick(tr); return; }
      const all = [...tbody.querySelectorAll("tr[data-code]")]; const i = all.indexOf(tr);
      const to = { ArrowDown: i + 1, ArrowUp: i - 1, Home: 0, End: all.length - 1, PageDown: i + 10, PageUp: i - 10 }[e.key];
      if (to === undefined) return;
      e.preventDefault();
      const next = all[Math.max(0, Math.min(all.length - 1, to))];
      rove(next); next.focus();
    });
    filter.addEventListener("input", renderBody);
    viewBtns.forEach((b) => b.addEventListener("click", () => {
      view = b.dataset.view;
      markView();
      if (sortKey !== "name" && !viewCols().some(([k]) => k === sortKey)) { sortKey = "name"; sortDir = 1; }
      renderHead(); renderBody();
    }));

    radios.forEach((r) => { r.checked = r.value === current; });
    layerSelect.value = current;
    markPair();
    refresh();
  }
})();
