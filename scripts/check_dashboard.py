"""Check the GridPop dashboard in docs/ against its sources (started 25 Nov 2026).

  .venv/bin/python scripts/check_dashboard.py               every check (needs output/)
  .venv/bin/python scripts/check_dashboard.py --bundle-only checks that need only docs/ (for CI)

The checks, after scripts/check_deck.mjs (Dionysus decks):
  1. every fact in docs/bundle/facts.json is recomputed here, independently of the
     build, from its source file in output/ (unrounded tables), and matches;
  2. where the pipeline's own summaries hold the same figure rounded to 2 decimals
     (summary.json, access.csv), the fact rounds to it;
  3. every number on the page sits in a fact span whose text is that fact,
     formatted, or in a short list of fixed wordings (units, years, licence);
     a number typed by hand fails; bar lengths and dot positions match their facts
     and lie on their chart's scale; each chart's axis labels name its scale's ends, and an
     axis that does not start at zero carries a break mark; the value a "fewer than 10" cell
     takes in averages is the same in app.js and in the page's Methods; the "within N" band of
     Compare two equals the cells' rounding step and is the N the page names;
  4. the province table (provinces.json and .csv) matches the sources;
  5. each 1 km layer unpacks to the counts the build recorded and, recomputed
     from its source raster, to the same cells; no cell shows a count under 10;
  6. docs/ holds only the expected files.
Exit code 1 if anything fails.
"""
import gzip
import json
import math
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
OUT = ROOT / "output"
VAL = OUT / "validation"
BUNDLE_ONLY = "--bundle-only" in sys.argv[1:]
problems = []


def fail(msg):
    problems.append(msg)
    print("FAIL ", msg)


def close(a, b, tol=1e-9):
    return math.isclose(float(a), float(b), rel_tol=tol, abs_tol=tol)


facts = {k: v["value"] for k, v in json.loads((DOCS / "bundle" / "facts.json").read_text()).items()}


# ---------------------------------------------------------------- 1, 2: facts from the sources

def expected_facts():
    """Each fact computed a second time, from the source files, without the build's code."""
    e = {}
    j = lambda n: json.loads((OUT / n).read_text())
    for y in (2019, 2024):
        s = j(f"04_summary_{y}.json")
        e[f"reg{y}_registry"] = s["nhso_total"]
        e[f"reg{y}_placed"] = s["placed_nhso"]
        # the parts, each rounded to a person, add up to the whole
        if abs(s["placed_nhso"] - (s["placed"]["uc"] + s["placed"]["stp"] + s["placed"]["other"])) > 2:
            fail(f"04_summary_{y}.json: placed_nhso is not the sum of its parts")
        e[f"ucs{y}_placed"] = s["placed"]["uc"]
        if y == 2024:
            e["reg2024_left_out"] = sum(s["unplaced"].values())
            e["zones2024"] = s["zones"]
    s8 = j("08_summary.json")
    rf = pd.read_csv(VAL / "resident_factors.csv")
    rf["code"] = rf.iloc[:, 0].astype(str)
    p24 = pd.read_csv(VAL / "province_2024.csv", dtype={"tambon": str})
    e["census2025"] = int(p24.census.sum())
    e["cen2025_placed"] = s8["resident_total"]
    e["gap2025"] = int(p24.census.sum()) - s8["registered_total"]
    e["factor_national"] = p24.census.sum() / s8["registered_total"]
    e["factor_bangkok"] = float(rf.loc[rf.code == "10", "census"].iloc[0] / rf.loc[rf.code == "10", "registered"].iloc[0])
    ratio = rf.census / rf.registered
    e["factor_min"], e["factor_max"] = float(ratio.min()), float(ratio.max())
    # the provinces at each end, by code, named from the boundary file the build copies
    geo = json.loads((ROOT / "dashboard" / "provinces.geojson").read_text())
    names = {f["properties"]["ADM1_PCODE"][2:]: f["properties"]["ADM1_EN"] for f in geo["features"]}
    e["factor_min_province"] = names[rf.code[ratio.idxmin()]]
    e["factor_max_province"] = names[rf.code[ratio.idxmax()]]
    sm = json.loads((VAL / "summary.json").read_text())
    e["wp2020_placed"] = sm["worldpop_tha_ppp_2020_UNadj_constrained_total"]
    e["wp2025_placed"] = sm["worldpop_tha_pop_2025_CN_100m_R2025A_v1_total"]

    v3 = pd.read_csv(VAL / "v3_tambon_2019.csv")
    obs = v3["dopa"].to_numpy(float)
    e["holdout_tambons"] = len(v3)

    def ape(col):
        return np.abs(v3[col].fillna(0).to_numpy(float) - obs) / np.clip(obs, 1, None) * 100

    def pct_rmse(col):
        return math.sqrt(np.mean((v3[col].fillna(0).to_numpy(float) - obs) ** 2)) / obs.mean() * 100

    for key, col in [("forest", "rf_per_building_province_cv"), ("bcount", "building_count"),
                     ("settled", "settled_area"), ("areal", "areal"), ("wp2020", "worldpop_2020")]:
        e[f"holdout_{key}_median_ape"] = float(np.median(ape(col)))
    e["holdout_forest_pct_rmse"] = pct_rmse("rf_per_building_province_cv")
    e["holdout_bcount_pct_rmse"] = pct_rmse("building_count")
    f = v3.rf_per_building_province_cv.fillna(0).to_numpy(float)
    e["holdout_forest_r2"] = 1 - np.sum((f - obs) ** 2) / np.sum((obs - obs.mean()) ** 2)

    e["census_provinces"] = len(p24)
    c = p24.census.to_numpy(float)
    for key, col in [("reg", "nhso"), ("dopa", "dopa"), ("wp2025", "worldpop")]:
        e[f"census_{key}_mape"] = float(np.mean(np.abs(p24[col].to_numpy(float) - c) / c) * 100)

    def dissim(a, b):
        a, b = np.asarray(a, float), np.asarray(b, float)
        return 50 * np.sum(np.abs(a / a.sum() - b / b.sum()))

    e["d_reg_dopa_province"] = dissim(p24.nhso, p24.dopa)
    t = pd.read_csv(VAL / "tambon_2024.csv", dtype={"tambon": str})
    d = t.assign(district=t.tambon.str[:4]).groupby("district")[["nhso", "dopa"]].sum()
    e["d_reg_dopa_district"] = dissim(d.nhso, d.dopa)

    a = pd.read_csv(VAL / "access_by_province.csv", dtype={"prov": str})
    a = a[a.network == "class_P"]
    share = lambda layer: a.loc[a.layer == layer, "in2"].sum() / a.loc[a.layer == layer, "pop"].sum() * 100
    for key, layer in {"wp2020": "worldpop_2020", "wp2025": "worldpop_2025", "cen2025": "gridpop_resident_2025",
                       "reg2024": "gridpop_all_2024", "ucs2024": "gridpop_uc_2024",
                       "wp2020_census": "worldpop_2020_at_census_province_totals",
                       "bcount_census": "building_count_at_census_province_totals"}.items():
        e[f"access2_{key}"] = share(layer)
    e["access2_gap"] = e["access2_wp2020"] - e["access2_cen2025"]
    e["access2_between"] = e["access2_wp2020"] - e["access2_wp2020_census"]
    e["access2_within"] = e["access2_wp2020_census"] - e["access2_cen2025"]
    acc = pd.read_csv(VAL / "access.csv")
    e["class_p_units"] = int(acc[acc.network == "class_P"].units.unique().item())
    return e, sm, acc


def pipeline_rounded(sm, acc):
    """Facts the pipeline also reports, rounded to 2 decimals (percentages) or 4 (fractions)."""
    v3, v1, v4 = sm["V3_2019"], sm["V1_2024"], sm["V4_2024"]
    acc = acc[acc.network == "class_P"].set_index("layer").within_2km_pct
    return {
        "holdout_forest_median_ape": v3["rf_per_building_province_cv"]["median_APE"],
        "holdout_bcount_median_ape": v3["building_count"]["median_APE"],
        "holdout_settled_median_ape": v3["settled_area"]["median_APE"],
        "holdout_areal_median_ape": v3["areal"]["median_APE"],
        "holdout_wp2020_median_ape": v3["worldpop_2020"]["median_APE"],
        "holdout_forest_pct_rmse": v3["rf_per_building_province_cv"]["pct_RMSE"],
        "holdout_bcount_pct_rmse": v3["building_count"]["pct_RMSE"],
        "census_reg_mape": v1["nhso"]["MAPE"], "census_dopa_mape": v1["dopa"]["MAPE"],
        "census_wp2025_mape": v1["worldpop"]["MAPE"],
        "d_reg_dopa_province": v4["province"]["nhso_vs_dopa"] * 100,
        "d_reg_dopa_district": v4["district"]["nhso_vs_dopa"] * 100,
        "access2_wp2020": acc["worldpop_2020"], "access2_wp2025": acc["worldpop_2025"],
        "access2_cen2025": acc["gridpop_resident_2025"], "access2_reg2024": acc["gridpop_all_2024"],
        "access2_ucs2024": acc["gridpop_uc_2024"],
        "access2_wp2020_census": acc["worldpop_2020_at_census_province_totals"],
        "access2_bcount_census": acc["building_count_at_census_province_totals"],
    }


def check_facts():
    e, sm, acc = expected_facts()
    for k in sorted(set(facts) | set(e)):
        if k == "built":
            continue
        if k not in e:
            fail(f"fact {k} has no independent recomputation in this checker")
        elif k not in facts:
            fail(f"fact {k} is recomputed here but missing from facts.json")
        elif isinstance(e[k], str) or isinstance(facts[k], str):
            if facts[k] != e[k]:
                fail(f"fact {k}: facts.json {facts[k]!r}, sources give {e[k]!r}")
        elif not close(facts[k], e[k]):
            fail(f"fact {k}: facts.json {facts[k]!r}, sources give {e[k]!r}")
    for k, v in pipeline_rounded(sm, acc).items():
        if abs(facts[k] - v) > 0.0051:
            fail(f"fact {k} = {facts[k]:.4f} does not round to the pipeline's {v}")
    r2 = sm["V3_2019"]["rf_per_building_province_cv"]["R2"]
    if abs(facts["holdout_forest_r2"] - r2) > 0.00006:
        fail(f"fact holdout_forest_r2 = {facts['holdout_forest_r2']:.5f} does not round to the pipeline's {r2}")
    print(f"facts: {len(e)} recomputed from output/, {len(pipeline_rounded(sm, acc)) + 1} also against the pipeline's rounded summaries")


# ---------------------------------------------------------------- 3: the page

def fmt(v, kind):
    if kind == "int":
        return "{:,}".format(int(round(v)))
    if kind == "m2":
        return "%.2f million" % (v / 1e6)
    if kind in ("pct1", "pt1"):
        return "%.1f" % v + ("%" if kind == "pct1" else "")
    if kind in ("dec2", "dec3"):
        return ("%." + kind[-1] + "f") % v
    if kind == "raw":
        return str(v)
    raise ValueError(kind)


MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Oct|Nov|Dec"
# Fixed wordings that carry a number but no data: units of the grid and distances, years,
# dates, the licence, the version, the DOI prefix and the rounding rule.
ALLOWED = [
    r"\b(19|20)\d\d\b(–((19|20)\d\d|\d\d)\b)?",
    rf"\b\d{{1,2}} ({MONTHS})\b",
    r"\b(100|90) m\b", r"\b[125] km\b", r"\b(3|30) arc-seconds\b",
    r"\bnearest 10\b", r"\b[Ff]ewer than 10\b", r"\b4\.0\b", r"\bv0\.1\b", r"10\.5281/zenodo(\.\d+)?",
    r"\bR2025A\b", r"\bGlobal2\b",
]


class Page(HTMLParser):
    """Collects the fact spans, the loose text, and each chart (<ul class="bars|dots">) with its
    bars (data-bar, 0..data-max), dots and guide lines (data-dot, data-guide, data-min..data-max)
    and axis labels (<span data-scale="N" data-unit="%">, filled by the build)."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack, self.spans, self.text, self.bars, self.dots, self.skip = [], [], [], [], [], 0
        self.charts, self.chart, self.stray_scales = [], None, []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ("script", "style"):
            self.skip += 1
        for k in ("title", "aria-label", "placeholder", "alt"):
            if a.get(k):
                self.text.append(a[k])
        if tag == "meta" and a.get("name") == "description":
            self.text.append(a.get("content", ""))
        if tag == "ul" and {"bars", "dots"} & set(a.get("class", "").split()):
            self.chart = {"bars": [], "dots": [], "scales": [], "breaks": 0}
            self.charts.append(self.chart)
        if self.chart is not None and "axis-break" in a.get("class", "").split():
            self.chart["breaks"] += 1
        if "data-bar" in a:
            rec = (a["data-bar"], float(a["data-max"]), a.get("style", ""))
            self.bars.append(rec)
            if self.chart is not None:
                self.chart["bars"].append(rec)
        for attr, var in (("data-dot", "--x"), ("data-guide", "--g")):
            if attr in a:
                rec = (a[attr], float(a["data-min"]), float(a["data-max"]), var, a.get("style", ""))
                self.dots.append(rec)
                if self.chart is not None:
                    self.chart["dots"].append(rec)
        if tag in ("br", "meta", "link", "input", "img"):
            return
        scale = (float(a["data-scale"]), a.get("data-unit", "")) if "data-scale" in a else None
        self.stack.append((tag, a.get("data-f"), a.get("data-fmt"), [], scale))

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.skip -= 1
        while self.stack:
            t, key, kind, buf, scale = self.stack.pop()
            if key:
                self.spans.append((key, kind, "".join(buf)))
            if scale:
                (self.chart["scales"] if self.chart is not None else self.stray_scales).append((*scale, "".join(buf)))
            if t == tag:
                break
        if tag == "ul":
            self.chart = None

    def handle_data(self, data):
        if self.skip:
            return
        inside = next((s for s in reversed(self.stack) if s[1] or s[4]), None)
        if inside:
            inside[3].append(data)
        else:
            self.text.append(data)


def check_page():
    page = Page()
    page.feed((DOCS / "index.html").read_text())
    for key, kind, text in page.spans:
        if key not in facts:
            fail(f"page: span for unknown fact {key}")
        elif text != fmt(facts[key], kind):
            fail(f"page: {key} shows {text!r}, the fact formats as {fmt(facts[key], kind)!r}")
    for key, mx, style in page.bars:
        m = re.search(r"--w:([\d.]+)%", style)
        if not 0 <= facts[key] <= mx:
            fail(f"page: bar {key} = {facts[key]} lies outside its scale 0-{mx:g}")
        if not m or abs(float(m.group(1)) - 100 * facts[key] / mx) > 0.006:
            fail(f"page: bar {key} has {style!r}, expected {100 * facts[key] / mx:.2f}%")
    for key, lo, hi, var, style in page.dots:
        m = re.search(re.escape(var) + r":([\d.]+)%", style)
        want = 100 * (facts[key] - lo) / (hi - lo)
        if not lo <= facts[key] <= hi:
            fail(f"page: {key} = {facts[key]} lies outside its axis {lo:g}-{hi:g}")
        if not m or abs(float(m.group(1)) - want) > 0.006:
            fail(f"page: dot {key} has {style!r}, expected {var}:{want:.2f}%")
    # Axis labels are design constants, not data: each must equal an end of its own chart's scale,
    # every mark in a chart must share that scale, and the scale's ends must be labelled
    # (a bar chart's top; a dot chart's both ends, since its axis need not start at zero).
    labels = 0
    for i, ch in enumerate(page.charts, 1):
        los = ({0.0} if ch["bars"] else set()) | {lo for _, lo, _, _, _ in ch["dots"]}
        his = {mx for _, mx, _ in ch["bars"]} | {hi for _, _, hi, _, _ in ch["dots"]}
        if len(los) != 1 or len(his) != 1:
            fail(f"page: chart {i} mixes scales: from {sorted(los)} to {sorted(his)}")
            continue
        lo, hi = los.pop(), his.pop()
        want = {hi} | ({lo} if lo != 0 else set())
        got = set()
        for val, unit, text in ch["scales"]:
            labels += 1
            if text != f"{val:g}{unit}":
                fail(f"page: chart {i} axis label {text!r} does not read data-scale {val:g}{unit}")
            if val not in (lo, hi):
                fail(f"page: chart {i} axis label {text!r} is not an end of its scale {lo:g}-{hi:g}")
            got.add(val)
        if got != want:
            fail(f"page: chart {i} labels {sorted(got)}, its scale's ends are {sorted(want)}")
        if lo != 0 and not ch["breaks"]:
            fail(f"page: chart {i} starts at {lo:g}, not zero, but its axis has no break mark")
        if lo == 0 and ch["breaks"]:
            fail(f"page: chart {i} starts at zero but its axis has a break mark")
    for val, unit, text in page.stray_scales:
        fail(f"page: axis label {text!r} sits outside any chart")
    # Zoomed out, a "fewer than 10" cell counts as UNDER_AS in the averages (app.js); Methods says
    # so in the words "count as N", which are a fixed wording only while N is that constant
    allowed = list(ALLOWED)
    m = re.search(r"const UNDER_AS = (\d+);", (DOCS / "app.js").read_text())
    if not m:
        fail("docs/app.js does not name UNDER_AS, the value a 'fewer than 10' cell takes in averages")
    else:
        allowed.append(rf"\bcount as {m.group(1)}\b")
        if not any(re.search(rf"\bcount as {m.group(1)}\b", t) for t in page.text):
            fail(f"page: Methods does not say that cells with fewer than 10 count as {m.group(1)} in averages")
    # Compare two shows |A - B| under WITHIN as "within N" (app.js). A difference of two cells rounded
    # to the nearest round_to is only known to about that step, so the band must equal it; "within N"
    # is a fixed wording only for that N.
    rt = json.loads((DOCS / "bundle" / "grid" / "meta.json").read_text())["round_to"]
    w = re.search(r"const WITHIN = (\d+);", (DOCS / "app.js").read_text())
    if not w:
        fail("docs/app.js does not name WITHIN, the band Compare two shows as 'within N'")
    elif int(w.group(1)) != rt:
        fail(f"docs/app.js: WITHIN = {w.group(1)}, but the cells are rounded to the nearest {rt}")
    else:
        allowed.append(rf"\bwithin {w.group(1)}\b")
    loose = 0
    for chunk in page.text:
        masked = chunk
        for pat in allowed:
            masked = re.sub(pat, " ", masked)
        for m in re.finditer(r"\d[\d,]*(?:\.\d+)?", masked):
            loose += 1
            ctx = chunk.strip().replace("\n", " ")[:90]
            fail(f"page: number {m.group(0)!r} is not in a fact span or a fixed wording: “{ctx}”")
    print(f"page: {len(page.spans)} fact spans, {len(page.bars)} bars and {len(page.dots)} dots match facts.json; "
          f"{labels} axis labels on {len(page.charts)} charts match their scales; {loose} loose numbers")


# ---------------------------------------------------------------- 4: province table

def check_provinces():
    rows = json.loads((DOCS / "bundle" / "provinces.json").read_text())
    csv = pd.read_csv(DOCS / "bundle" / "provinces.csv", dtype={"code": str}).set_index("code")
    if len(rows) != len(csv):
        fail("provinces.csv and provinces.json differ in length")
    for r in rows:
        c = csv.loc[r["code"]]
        for k, v in r.items():
            if k in ("code", "name"):
                continue
            nd = 0 if k in ("reg2019", "reg2024", "ucs2019", "ucs2024", "census2025", "wp2020", "wp2025") else 4 if k == "factor" else 2
            if abs(round(v, nd) - c[k]) > 10 ** -nd / 2 + 1e-9:
                fail(f"provinces.csv {r['code']} {k}: {c[k]} vs {v}")
        # the smallest number of people any row describes (privacy: no small counts)
        if min(r["reg2019"], r["reg2024"], r["ucs2019"], r["ucs2024"]) < 1000:
            fail(f"provinces: {r['name']} has a registry total under 1,000")
    if BUNDLE_ONLY:
        print(f"provinces: {len(rows)} rows, csv matches json")
        return
    p20 = pd.read_csv(VAL / "province_2019.csv", dtype={"tambon": str}).set_index("tambon")
    p24 = pd.read_csv(VAL / "province_2024.csv", dtype={"tambon": str}).set_index("tambon")
    rf = pd.read_csv(VAL / "resident_factors.csv")
    rf = rf.set_index(rf.iloc[:, 0].astype(str))
    a = pd.read_csv(VAL / "access_by_province.csv", dtype={"prov": str})
    a = a[a.network == "class_P"]
    layer = {"reg2024": "gridpop_all_2024", "ucs2024": "gridpop_uc_2024", "cen2025": "gridpop_resident_2025",
             "wp2020": "worldpop_2020", "wp2025": "worldpop_2025"}
    geo = json.loads((DOCS / "bundle" / "provinces.geojson").read_text())
    names = {f["properties"]["ADM1_PCODE"][2:]: f["properties"]["ADM1_EN"] for f in geo["features"]}
    if sorted(r["code"] for r in rows) != sorted(p24.index):
        fail("provinces.json does not list exactly the provinces of province_2024.csv")
    for r in rows:
        code = r["code"]
        want = {"name": names[code], "reg2019": p20.at[code, "nhso"], "reg2024": p24.at[code, "nhso"],
                "ucs2019": p20.at[code, "uc"], "ucs2024": p24.at[code, "uc"], "census2025": p24.at[code, "census"],
                "factor": rf.at[code, "census"] / rf.at[code, "registered"],
                "wp2020": p20.at[code, "worldpop"], "wp2025": p24.at[code, "worldpop"]}
        for k, lay in layer.items():
            g = a[(a.layer == lay) & (a.prov == code)]
            want[f"access2_{k}"] = g.in2.sum() / g["pop"].sum() * 100
        for k, v in want.items():
            if k == "name":
                if r[k] != v:
                    fail(f"provinces {code}: name {r[k]!r} vs {v!r}")
            elif not close(r[k], v, 1e-6):
                fail(f"provinces {code} {k}: {r[k]} vs sources {v}")
    print(f"provinces: {len(rows)} rows recomputed from output/validation/")


# ---------------------------------------------------------------- 5: the 1 km layers

def check_grid():
    meta = json.loads((DOCS / "bundle" / "grid" / "meta.json").read_text())
    n = meta["rows"] * meta["cols"]
    to = meta["round_to"]
    fresh = None
    if not BUNDLE_ONLY:
        sys.path.insert(0, str(ROOT / "scripts"))
        import build_dashboard as b  # the build's raster readers; the encoding is checked below
        T, shape = b.grid_frame()
        fresh = {L["key"]: (b.to_blocks_grid(OUT / L["file"], shape) if "file" in L else b.to_blocks_worldpop(L["path"], T, shape)[0])
                 for L in b.LAYERS}
    for key, m in meta["layers"].items():
        codes = np.frombuffer(gzip.decompress((DOCS / m["file"]).read_bytes()), "<u2")
        if codes.size != n:
            fail(f"grid {key}: {codes.size} cells, expected {n}")
            continue
        shown = np.where(codes >= 2, (codes.astype(np.int64) - 1) * to, 0)
        if int((codes > 0).sum()) != m["cells"] or int(shown.sum()) != m["shown_sum"] or int((codes == 1).sum()) != m["cells_under"]:
            fail(f"grid {key}: unpacked counts differ from meta.json")
        # the rounded cells add up to the layer total within the rounding
        slack = to / 2 * int((codes >= 2).sum()) + to * int((codes == 1).sum())
        if abs(shown.sum() - m["total"]) > slack:
            fail(f"grid {key}: cells add to {shown.sum():,}, layer total {m['total']:,}")
        if not close(m["total"], facts[f"{key}_placed"]):
            fail(f"grid {key}: meta total {m['total']} is not fact {key}_placed")
        if fresh is not None:
            v = fresh[key].ravel()
            want = np.where(v <= 0, 0, np.where(v < to, 1, np.floor(v / to + 0.5) + 1))
            # values exactly at a half are rounded either way by the build (numpy rounds half to even)
            off = np.abs(want - codes) > 0
            half = np.isclose((v / to) % 1, 0.5)
            if (off & ~half).any():
                fail(f"grid {key}: {int((off & ~half).sum())} cells differ from the source raster")
            # the layer totals in the summaries were summed in float32: allow a few people
            if abs(v.sum() - m["total"]) > max(10, 2e-7 * m["total"]):
                fail(f"grid {key}: source raster sums to {v.sum():,.0f}, meta total {m['total']:,}")
    pidx = np.frombuffer(gzip.decompress((DOCS / meta["province_file"]).read_bytes()), "u1")
    if pidx.size != n or pidx.max() > len(meta["province_codes"]):
        fail("grid: province index has the wrong size or codes")
    print(f"grid: {len(meta['layers'])} layers unpack to meta.json" + ("" if BUNDLE_ONLY else " and match their source rasters")
          + f"; no cell shows a count under {to}")


# ---------------------------------------------------------------- 6: files

EXPECTED = {"index.html", "app.js", "style.css", "bundle/facts.json", "bundle/provinces.json",
            "bundle/provinces.csv", "bundle/provinces.geojson", "bundle/grid/meta.json", "bundle/grid/province.u8.gz"} | \
           {f"bundle/grid/{k}.u16.gz" for k in ("reg2019", "reg2024", "ucs2019", "ucs2024", "cen2025", "wp2020", "wp2025")}


def check_files():
    found = {str(p.relative_to(DOCS)) for p in DOCS.rglob("*") if p.is_file() and p.name != ".DS_Store"}
    for f in sorted(found - EXPECTED):
        fail(f"docs/{f} is not an expected dashboard file")
    for f in sorted(EXPECTED - found):
        fail(f"docs/{f} is missing")
    for f in ("index.html", "app.js", "bundle/facts.json"):
        t = (DOCS / f).read_text()
        for word in ("nhso_pop", "gridded_pop", "data/interim", "/Users/"):
            if word in t:
                fail(f"docs/{f} mentions {word!r}")
    # Privacy guard (Heimdall L2, 25 Nov 2026): STP, the other-rights pool and the people left
    # unplaced must never appear on their own, or a small count falls out by subtraction
    banned = {"stp", "other", "unplaced", "moved_to_province_pool"}

    def keys(o):
        if isinstance(o, dict):
            for k, v in o.items():
                yield k
                yield from keys(v)
        elif isinstance(o, list):
            for v in o:
                yield from keys(v)
    tokens = lambda name: set(re.split(r"[^a-z]+", re.sub(r"([a-z])([A-Z])", r"\1_\2", name).lower())) | {name.lower()}
    for f in ("bundle/facts.json", "bundle/provinces.json", "bundle/grid/meta.json"):
        hit = sorted(k for k in set(keys(json.loads((DOCS / f).read_text()))) if banned & tokens(k))
        if hit:
            fail(f"docs/{f} has keys {hit}")
    head = (DOCS / "bundle" / "provinces.csv").read_text().splitlines()[0].split(",")
    hit = [c for c in head if banned & tokens(c)]
    if hit:
        fail(f"docs/bundle/provinces.csv has columns {hit}")
    if not BUNDLE_ONLY:
        # the UCS and registry totals before placement: with the placed totals they would give
        # the unplaced breakdown, whose "other" part is a single-digit group
        # (every number on the page is a fact, check 3, so the facts are what to search)
        whole = {round(x) for x in facts.values() if isinstance(x, (int, float)) and float(x).is_integer()}
        for y in (2019, 2024):
            s = json.loads((OUT / f"04_summary_{y}.json").read_text())
            pl, un = s["placed"], s["unplaced"]
            # every part and pair below the registry's own placed and unplaced totals (which may show)
            parts = {pl["stp"], pl["other"], pl["uc"] + un["UC"], pl["stp"] + un["STP"], pl["other"] + un["OTHER"],
                     un["UC"], un["STP"], un["OTHER"], un["UC"] + un["STP"], un["UC"] + un["OTHER"], un["STP"] + un["OTHER"],
                     s.get("moved_to_province_pool", 0)}
            parts -= {sum(un.values())}
            if parts & whole:
                fail(f"a published fact equals a part of the registry before or outside placement ({y})")
    print(f"files: {len(found)} in docs/")


def main():
    if not BUNDLE_ONLY:
        check_facts()
    check_page()
    check_provinces()
    check_grid()
    check_files()
    print(f"\n{len(problems)} problems" if problems else "\nAll checks pass.")
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
