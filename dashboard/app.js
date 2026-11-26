/* GridPop dashboard: one map of the 1 km layers and a province table.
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
    const rgba = RAMP.map((h) => { const n = parseInt(h.slice(1), 16); return [(n >> 16) & 255, (n >> 8) & 255, n & 255]; });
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
      const d = data[current];
      if (!d) return;
      const z = coords.z; const scale = 256 * 2 ** z;
      const W = tile.width; const H = tile.height;
      const f = factorAt(z);
      const cls = levelClasses(d, f);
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
          const col = rgba[k - 1]; px[o] = col[0]; px[o + 1] = col[1]; px[o + 2] = col[2]; px[o + 3] = 255;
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
    function renderLegend() {
      const f = factorNow();
      const wp = LAYERS[current].src === "worldpop";
      legend.classList.toggle("short", legendShort);
      legend.innerHTML =
        `<button class="lg-toggle" type="button" aria-expanded="${!legendShort}" aria-label="${legendShort ? "Show the whole legend" : "Shorten the legend"}">${legendShort ? "+" : "−"}</button>` +
        `<div class="ttl" id="legend-ttl">People per 1 km cell${f > 1 ? `<span class="avg">averaged over ${f} × ${f} km at this zoom</span>` : ""}</div>` +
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

    /* ---------- layer picker: the radio list (wide screens) and the select (narrow) ---------- */
    const radios = [...document.querySelectorAll('#layer-list input[name="layer"]')];
    const layerSelect = document.getElementById("layer-select");
    const cards = [...document.querySelectorAll(".layer-card")];
    // on narrow screens the list is hidden: each card repeats its source's "use it for" line
    cards.forEach((c) => {
      const r = radios.find((x) => x.value === c.dataset.layer);
      const use = r && r.closest(".lgrp").querySelector(".lgrp-use");
      if (use) { const p = document.createElement("p"); p.className = "layer-use"; p.textContent = use.textContent; c.querySelector(".layer-total").after(p); }
    });
    function setLayer(key) {
      current = key; store.set("gridpop-layer", key);
      const L0 = LAYERS[key];
      radios.forEach((r) => { r.checked = r.value === key; });
      layerSelect.value = key;
      cards.forEach((c) => { c.hidden = c.dataset.layer !== key; });
      markColumn();
      renderProvCard();
      renderLegend();
      statusText = `Loading ${L0.name}…`; statusRound = false; renderStatus();
      load(key).then(() => {
        if (current !== key) return;
        cells.redraw();
        statusText = L0.name; statusRound = true; renderStatus();
        // the other layers next, for the tooltip
        ORDER.filter((k) => !data[k]).reduce((p, k) => p.then(() => load(k)), Promise.resolve()).catch(fail);
      }).catch(fail);
    }
    radios.forEach((r) => r.addEventListener("change", () => { if (r.checked) setLayer(r.value); }));
    layerSelect.addEventListener("change", () => setLayer(layerSelect.value));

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
      let vals; let sub;
      if (f === 1) {
        vals = ORDER.map((k) => (data[k] ? data[k].codes[i] : undefined));
        if (!vals.some((v) => v)) { tip.hidden = true; return; }
        vals = vals.map(shown);
        sub = "People in this 1 km cell";
      } else {
        const r0 = Math.floor(r / f) * f; const c0 = Math.floor(c / f) * f;
        const avgs = ORDER.map((k) => (data[k] ? blockAvg(data[k], r0, c0, f) : undefined));
        if (!avgs.some((v) => v > 0)) { tip.hidden = true; return; }
        vals = avgs.map(shownAvg);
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
      tip.innerHTML = `<div class="t-head">${p ? esc(p.name) : "Outside the province boundaries"}</div>` +
        `<div class="t-sub">${sub}</div><table>${ORDER.map((k, j) =>
          `<tr class="${k === current ? "on" : ""}"><td>${LAYERS[k].name}</td><td>${vals[j]}</td></tr>`).join("")}</table>` +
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
      document.getElementById("prov-dl").innerHTML = ORDER.map((k) => line(LAYERS[k].short, p[LAYERS[k].col], "int", k === current ? "on" : "")).join("") +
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
    function renderHead() {
      const v = VIEWS[view];
      thead.innerHTML = `<tr><th scope="col" aria-sort="${ariaSort("name")}" data-k="name"><button type="button">${headLabel("Province", "name")}</button></th>` +
        v.cols.map(([k, label, , sub]) => `<th scope="col" data-k="${k}" aria-sort="${ariaSort(k)}"><button type="button">${headLabel(label, k)}${
          sub ? `<span class="th-sub">${esc(sub)}</span>` : ""}</button></th>`).join("") + "</tr>";
      thead.querySelectorAll("th").forEach((th) => th.querySelector("button").addEventListener("click", () => {
        const k = th.dataset.k;
        if (sortKey === k) sortDir = -sortDir; else { sortKey = k; sortDir = k === "name" ? 1 : -1; }
        renderHead(); renderBody();
        thead.querySelector(`th[data-k="${k}"] button`).focus();
      }));
      document.getElementById("table-note").textContent = v.note;
      table.tFoot.querySelectorAll("tr").forEach((tr) => { tr.hidden = tr.dataset.view !== view; });
      markColumn();
    }
    function renderBody() {
      const v = VIEWS[view]; const q = filter.value.trim().toLowerCase();
      const list = rows.filter((r) => !q || r.name.toLowerCase().includes(q))
        .sort((a, b) => (sortKey === "name" ? a.name.localeCompare(b.name) : a[sortKey] - b[sortKey]) * sortDir);
      tbody.innerHTML = list.length
        ? list.map((r) => `<tr data-code="${r.code}" tabindex="-1" class="${r.code === selected ? "sel" : ""}"><th scope="row">${esc(r.name)}</th>` +
          v.cols.map(([k, , kind]) => `<td>${fmt(r[k], kind)}</td>`).join("") + "</tr>").join("")
        : `<tr class="empty"><td colspan="${v.cols.length + 1}">No province matches “${esc(filter.value.trim())}”.</td></tr>`;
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
      const on = LAYER_COL[current] || [];
      thead.querySelectorAll("th").forEach((th) => th.classList.toggle("layer-on", on.includes(th.dataset.k)));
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
      viewBtns.forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
      if (sortKey !== "name" && !VIEWS[view].cols.some(([k]) => k === sortKey)) { sortKey = "name"; sortDir = 1; }
      renderHead(); renderBody();
    }));

    renderHead(); renderBody();
    renderLayerBox();
    setLayer(current);
  }
})();
