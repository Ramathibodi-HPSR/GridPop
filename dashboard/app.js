/* GridPop dashboard: one map of the 1 km layers and a province table.
   The numbers in the text were filled in by scripts/build_dashboard.py; this script
   draws the map from bundle/grid/*.u16.gz and the table from bundle/provinces.json.
   Grid codes per 1 km cell: 0 = nobody, 1 = fewer than 10 people, k >= 2 = (k - 1) x 10 people. */
(() => {
  "use strict";

  const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  const RAMP = [1, 2, 3, 4, 5, 6, 7, 8, 9].map((i) => css(`--d${i}`));
  const BREAKS = [10, 25, 50, 100, 250, 500, 1000, 2500];            // people per 1 km cell
  const LAYERS = {
    reg2020: { src: "registry", year: 2020, name: "Registry, June 2020", col: "reg2020" },
    reg2024: { src: "registry", year: 2024, name: "Registry, December 2024", col: "reg2024" },
    ucs2020: { src: "ucs", year: 2020, name: "UCS, June 2020", col: "ucs2020" },
    ucs2024: { src: "ucs", year: 2024, name: "UCS, December 2024", col: "ucs2024" },
    cen2025: { src: "census", year: 2025, name: "Census-adjusted, 2025", col: "census2025" },
    wp2020: { src: "worldpop", year: 2020, name: "WorldPop 2020", col: "wp2020" },
    wp2025: { src: "worldpop", year: 2025, name: "WorldPop 2025", col: "wp2025" },
  };
  const ORDER = Object.keys(LAYERS);
  const YEARS = { registry: [2020, 2024], ucs: [2020, 2024], census: [2025], worldpop: [2020, 2025] };
  const THAILAND = [[5.6, 97.3], [20.5, 105.7]];
  const NARROW = window.matchMedia("(max-width: 900px)").matches;
  const TOUCH = window.matchMedia("(hover: none)").matches;

  const fmt = (v, kind) => {
    if (v === null || v === undefined || Number.isNaN(v)) return "–";
    switch (kind) {
      case "int": return Math.round(v).toLocaleString("en-US");
      case "pct1": return `${v.toFixed(1)}%`;
      case "dec2": return v.toFixed(2);
      default: return String(v);
    }
  };
  const store = {
    get(k) { try { return localStorage.getItem(k); } catch { return null; } },
    set(k, v) { try { localStorage.setItem(k, v); } catch { /* private mode */ } },
  };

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
      return i + 1;   // 1..9
    };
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
    // where a 1 km cell is smaller than a screen pixel. "Fewer than 10" counts as 5 there.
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
            if (k) sum[rr + ((c / f) | 0)] += k === 1 ? 5 : (k - 1) * meta.round_to;
          }
        }
        const area = f * f;
        for (let i = 0; i < R * C; i++) out[i] = sum[i] > 0 ? classOf(sum[i] / area) : 0;
      }
      d.levels.set(f, out);
      return out;
    }

    /* ---------- map ---------- */
    const map = L.map("map", {
      zoomControl: true, attributionControl: true, minZoom: 5, maxZoom: 12, zoomSnap: 0.25, zoomDelta: 0.5,
      scrollWheelZoom: false, maxBounds: [[2, 93], [24, 110]], maxBoundsViscosity: 0.8,
    });
    map.attributionControl.setPrefix(false);
    // Fit Thailand, and fit again whenever the map box changes size (layout settling,
    // rotation), until the reader moves the map themselves
    let moved = false;
    const fit = () => { map.invalidateSize(); map.fitBounds(THAILAND, { padding: NARROW ? [4, 4] : [8, 8] }); };
    fit();
    let lastBox = ""; let fitTimer = null;
    new ResizeObserver(([e]) => {
      const box = `${Math.round(e.contentRect.width)}x${Math.round(e.contentRect.height)}`;
      if (box === lastBox || e.contentRect.height === 0) return;
      lastBox = box;
      clearTimeout(fitTimer);
      fitTimer = setTimeout(() => (moved ? map.invalidateSize() : fit()), 120);
    }).observe(document.getElementById("map"));
    ["mousedown", "touchstart", "wheel", "keydown"].forEach((ev) =>
      map.getContainer().addEventListener(ev, () => { moved = true; }, { passive: true }));
    // The page scrolls past the map: the wheel zooms only after a click on the map
    map.on("click focus", () => map.scrollWheelZoom.enable());
    map.getContainer().addEventListener("mouseleave", () => map.scrollWheelZoom.disable());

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
    const selLayer = L.geoJSON(null, { renderer: canvas, interactive: false, style: { color: css("--text"), weight: 2, fill: false } }).addTo(map);

    let current = store.get("gridpop-layer");
    if (!LAYERS[current]) current = "reg2024";
    const rgba = RAMP.map((h) => { const n = parseInt(h.slice(1), 16); return [(n >> 16) & 255, (n >> 8) & 255, n & 255]; });
    const DPR = Math.min(2, window.devicePixelRatio || 1);
    const Cells = L.GridLayer.extend({
      createTile(coords) {
        const tile = document.createElement("canvas");
        const s = this.getTileSize();
        tile.width = s.x * DPR; tile.height = s.y * DPR;
        drawTile(tile, coords);
        return tile;
      },
    });
    function drawTile(tile, coords) {
      const d = data[current];
      if (!d) return;
      const z = coords.z; const scale = 256 * 2 ** z;
      const W = tile.width; const H = tile.height;
      // one 1 km cell in screen pixels; average cells until one is at least a pixel
      const cellPx = meta.block_deg * scale / 360 * DPR;
      const f = 2 ** Math.max(0, Math.ceil(Math.log2(1.2 / cellPx)));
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

    /* ---------- legend ---------- */
    // Swatches name their range; tick labels sit on the class boundaries
    const n = (v) => v.toLocaleString("en-US");
    const ranges = RAMP.map((_, i) => (i === 0 ? "Fewer than 10 people" : i === RAMP.length - 1 ? `${n(BREAKS[i - 1])} people or more`
      : `${n(BREAKS[i - 1])}–${n(BREAKS[i] - 1)} people`));
    document.getElementById("legend").innerHTML =
      `<div class="ttl" id="legend-ttl">People per 1 km cell</div>` +
      `<div class="ramp" role="list" aria-labelledby="legend-ttl">${RAMP.map((c, i) => `<span role="listitem" title="${ranges[i]}" aria-label="${ranges[i]}" style="background:${c}"></span>`).join("")}</div>` +
      `<div class="ticks" aria-hidden="true">${[0, 2, 4, 7].map((i) => `<span style="left:${((i + 1) / RAMP.length) * 100}%">${n(BREAKS[i])}</span>`).join("")}</div>` +
      `<div class="row"><span class="sw" style="background:${css("--land")}"></span>No buildings, or no one counted</div>` +
      `<div class="row muted-row">Each cell rounded to the nearest 10 people. Zoomed out, cells are averaged.</div>`;

    /* ---------- layer picker ---------- */
    const srcBtns = [...document.querySelectorAll("#src-seg button")];
    const yearBtns = [...document.querySelectorAll("#year-seg button")];
    const cards = [...document.querySelectorAll(".layer-card")];
    const status = document.getElementById("map-status");
    const keyFor = (src, year) => ORDER.find((k) => LAYERS[k].src === src && LAYERS[k].year === year);
    function setLayer(key) {
      current = key; store.set("gridpop-layer", key);
      const L0 = LAYERS[key];
      srcBtns.forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.src === L0.src)));
      yearBtns.forEach((b) => {
        const y = +b.dataset.year;
        b.disabled = !YEARS[L0.src].includes(y);
        b.setAttribute("aria-pressed", String(y === L0.year));
      });
      cards.forEach((c) => { c.hidden = c.dataset.layer !== key; });
      markColumn();
      renderProvCard();
      status.textContent = `Loading ${L0.name}…`;
      load(key).then(() => {
        if (current !== key) return;
        cells.redraw();
        status.textContent = `${L0.name} · rounded to the nearest 10`;
        // the other layers next, for the tooltip
        ORDER.filter((k) => !data[k]).reduce((p, k) => p.then(() => load(k)), Promise.resolve()).catch(fail);
      }).catch(fail);
    }
    srcBtns.forEach((b) => b.addEventListener("click", () => {
      const src = b.dataset.src; const yrs = YEARS[src];
      const y = LAYERS[current].year;
      const year = yrs.includes(y) ? y : yrs.reduce((best, v) => (Math.abs(v - y) < Math.abs(best - y) ? v : best), yrs[yrs.length - 1]);
      setLayer(keyFor(src, year));
    }));
    yearBtns.forEach((b) => b.addEventListener("click", () => {
      const k = keyFor(LAYERS[current].src, +b.dataset.year);
      if (k) setLayer(k);
    }));

    /* ---------- tooltip ---------- */
    const tip = document.getElementById("tip");
    let tipTimer = null;
    const cellAt = (latlng) => {
      const r = Math.floor((meta.lat0 - latlng.lat) / meta.block_deg);
      const c = Math.floor((latlng.lng - meta.lon0) / meta.block_deg);
      return r >= 0 && r < meta.rows && c >= 0 && c < meta.cols ? r * meta.cols + c : -1;
    };
    const shown = (code) => (code === undefined ? "…" : code === 0 ? "–" : code === 1 ? "< 10" : fmt((code - 1) * meta.round_to, "int"));
    const provAt = (i) => (provIdx && provIdx[i] ? byCode.get(provCodes[provIdx[i] - 1]) : null);
    function showTip(i, e) {
      if (i < 0 || !data[current] || !data[current].codes[i]) {
        if (!ORDER.some((k) => data[k] && i >= 0 && data[k].codes[i])) { tip.hidden = true; return; }
      }
      const p = provAt(i);
      tip.innerHTML = `<div class="t-head">${p ? p.name : "Outside the province boundaries"}</div>` +
        `<div class="t-sub">People in this 1 km cell</div><table>${ORDER.map((k) =>
          `<tr class="${k === current ? "on" : ""}"><td>${LAYERS[k].name}</td><td>${shown(data[k] ? data[k].codes[i] : undefined)}</td></tr>`).join("")}</table>`;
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
      raf = requestAnimationFrame(() => showTip(cellAt(e.latlng), e.originalEvent));
    });
    map.on("mouseout", () => { tip.hidden = true; });
    map.on("movestart zoomstart", () => { if (!TOUCH) tip.hidden = true; });

    /* ---------- province selection ---------- */
    let selected = null;
    const card = document.getElementById("prov-card");
    const geoBy = new Map(geo.features.map((f) => [f.properties.ADM1_PCODE.slice(2), f]));
    function renderProvCard() {
      if (!selected) { card.hidden = true; return; }
      const p = byCode.get(selected);
      document.getElementById("prov-name").textContent = p.name;
      const line = (label, v, kind, on) => `<dt${on ? ' class="on"' : ""}>${label}</dt><dd>${fmt(v, kind)}</dd>`;
      document.getElementById("prov-dl").innerHTML = ORDER.map((k) => line(LAYERS[k].name, p[LAYERS[k].col], "int", k === current)).join("") +
        line("Census / registry", p.factor, "dec2") +
        line("Within 2 km of a unit, census-adjusted", p.access2_cen2025, "pct1");
      card.hidden = false;
    }
    function select(code, { fly = false } = {}) {
      selected = code;
      selLayer.clearLayers();
      if (code) selLayer.addData(geoBy.get(code));
      renderProvCard();
      tbody.querySelectorAll("tr").forEach((tr) => tr.classList.toggle("sel", tr.dataset.code === code));
      if (code && fly) { moved = true; map.flyToBounds(selLayer.getBounds(), { padding: [20, 20], duration: 0.6 }); }
    }
    document.getElementById("prov-clear").addEventListener("click", () => select(null));
    map.on("click", (e) => {
      const i = cellAt(e.latlng);
      if (TOUCH) showTip(i, e.originalEvent);
      const p = i >= 0 ? provAt(i) : null;
      if (p) {
        select(p.code);
        const tr = tbody.querySelector(`tr[data-code="${p.code}"]`);
        if (tr) wrap.scrollTop = tr.offsetTop - wrap.clientHeight / 2;
      }
    });

    /* ---------- province table ---------- */
    const VIEWS = {
      now: { note: "People placed in each province. Census: 1 April 2025, by usual residence; the census-adjusted layer matches it in every province.",
        cols: [["reg2024", "Registry, Dec 2024", "int"], ["ucs2024", "UCS, Dec 2024", "int"], ["census2025", "Census, Apr 2025", "int"],
          ["factor", "Census / registry", "dec2"], ["wp2025", "WorldPop 2025", "int"]] },
      y2020: { note: "People placed in each province, June 2020 registry, beside WorldPop 2020.",
        cols: [["reg2020", "Registry, Jun 2020", "int"], ["ucs2020", "UCS, Jun 2020", "int"], ["wp2020", "WorldPop 2020", "int"]] },
      access: { note: "Share of people within 2 km, in a straight line, of a class P unit of the 2026 registry, under each layer.",
        cols: [["access2_reg2024", "Registry, Dec 2024", "pct1"], ["access2_ucs2024", "UCS, Dec 2024", "pct1"], ["access2_cen2025", "Census-adjusted, 2025", "pct1"],
          ["access2_wp2020", "WorldPop 2020", "pct1"], ["access2_wp2025", "WorldPop 2025", "pct1"]] },
    };
    const LAYER_COL = { reg2020: ["reg2020"], reg2024: ["reg2024", "access2_reg2024"], ucs2020: ["ucs2020"], ucs2024: ["ucs2024", "access2_ucs2024"],
      cen2025: ["census2025", "access2_cen2025"], wp2020: ["wp2020", "access2_wp2020"], wp2025: ["wp2025", "access2_wp2025"] };
    const table = document.getElementById("prov-table");
    const thead = table.tHead; const tbody = table.tBodies[0];
    const wrap = table.closest(".table-wrap");
    const filter = document.getElementById("prov-filter");
    const viewBtns = [...document.querySelectorAll("#view-seg button")];
    let view = "now"; let sortKey = "name"; let sortDir = 1;
    function renderHead() {
      const v = VIEWS[view];
      thead.innerHTML = `<tr><th scope="col" aria-sort="${sortKey === "name" ? (sortDir > 0 ? "ascending" : "descending") : "none"}" data-k="name"><button type="button">Province</button></th>` +
        v.cols.map(([k, label]) => `<th scope="col" data-k="${k}" aria-sort="${sortKey === k ? (sortDir > 0 ? "ascending" : "descending") : "none"}"><button type="button">${label}</button></th>`).join("") + "</tr>";
      thead.querySelectorAll("th").forEach((th) => th.querySelector("button").addEventListener("click", () => {
        const k = th.dataset.k;
        if (sortKey === k) sortDir = -sortDir; else { sortKey = k; sortDir = k === "name" ? 1 : -1; }
        renderHead(); renderBody();
      }));
      document.getElementById("table-note").textContent = v.note;
      table.tFoot.querySelectorAll("tr").forEach((tr) => { tr.hidden = tr.dataset.view !== view; });
      markColumn();
    }
    function renderBody() {
      const v = VIEWS[view]; const q = filter.value.trim().toLowerCase();
      const list = rows.filter((r) => !q || r.name.toLowerCase().includes(q))
        .sort((a, b) => (sortKey === "name" ? a.name.localeCompare(b.name) : a[sortKey] - b[sortKey]) * sortDir);
      tbody.innerHTML = list.map((r) => `<tr data-code="${r.code}" tabindex="0" class="${r.code === selected ? "sel" : ""}"><th scope="row">${r.name}</th>` +
        v.cols.map(([k, , kind]) => `<td>${fmt(r[k], kind)}</td>`).join("") + "</tr>").join("");
      markColumn();
    }
    function markColumn() {
      if (!thead.rows.length) return;
      const on = LAYER_COL[current] || [];
      thead.querySelectorAll("th").forEach((th) => th.classList.toggle("layer-on", on.includes(th.dataset.k)));
    }
    const pick = (tr) => {
      select(tr.dataset.code, { fly: true });
      document.getElementById("explore").scrollIntoView({ behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
    };
    tbody.addEventListener("click", (e) => { const tr = e.target.closest("tr"); if (tr) pick(tr); });
    tbody.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { const tr = e.target.closest("tr"); if (tr) { e.preventDefault(); pick(tr); } } });
    filter.addEventListener("input", renderBody);
    viewBtns.forEach((b) => b.addEventListener("click", () => {
      view = b.dataset.view;
      viewBtns.forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
      if (sortKey !== "name" && !VIEWS[view].cols.some(([k]) => k === sortKey)) { sortKey = "name"; sortDir = 1; }
      renderHead(); renderBody();
    }));

    /* ---------- section links ---------- */
    const tocLinks = [...document.querySelectorAll(".toc a")];
    const sections = tocLinks.map((a) => document.querySelector(a.getAttribute("href")));
    let ticking = false;
    window.addEventListener("scroll", () => {
      if (ticking) return; ticking = true;
      requestAnimationFrame(() => {
        ticking = false;
        const line = window.innerHeight * 0.35;
        let on = -1;
        sections.forEach((s, i) => { if (s.getBoundingClientRect().top <= line) on = i; });
        tocLinks.forEach((a, i) => a.classList.toggle("on", i === on));
      });
    }, { passive: true });

    renderHead(); renderBody();
    setLayer(current);
  }
})();
