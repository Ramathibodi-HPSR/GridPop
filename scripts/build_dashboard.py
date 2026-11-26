"""Build the GridPop dashboard in docs/ from the pipeline outputs (started 25 Nov 2026).

  .venv/bin/python scripts/build_dashboard.py

Sources (read only):
  output/*.json, output/validation/*.csv     the pipeline's summaries and tables
  output/gridpop_*.tif                       the five GridPop layers
  WorldPop 2020 and R2025A 2025              the comparison layers (paths in pipeline/config.py)
  dashboard/provinces.geojson                OCHA/RTSD province boundaries, as in PC-Map v2

Writes docs/: index.html (dashboard/index.html with every number filled in),
app.js, style.css and bundle/ (not data/: the repo ignores every data/ folder). Never edit docs/ by hand.

Every number on the page is a fact computed here from a named source file, from
the unrounded tables where the summary JSON keeps only 2 decimals. The grids go
out at 1 km (30 arc-seconds, 10 x 10 grid cells), each cell rounded to the
nearest 10 people; a cell with fewer than 10 is shown as "fewer than 10", never
as its value. scripts/check_dashboard.py recomputes every fact independently and
checks the page against them.
"""
import datetime as dt
import gzip
import html
import json
import re
import shutil
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio
from rasterio import features

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))
from config import OUT, WORLDPOP_2020, WORLDPOP_R2025A  # noqa: E402

SRC = ROOT / "dashboard"
DOCS = ROOT / "docs"
VAL = OUT / "validation"
BLOCK = 10           # 10 x 10 cells of 3" = 30", as in 05_validate.py
ROUND_TO = 10        # people; cells under this are shown as "fewer than 10"

# The map layers, in the order of the layer picker
LAYERS = [
    {"key": "reg2019", "source": "registry", "year": 2019, "file": "gridpop_2019_all.tif"},
    {"key": "reg2024", "source": "registry", "year": 2024, "file": "gridpop_2024_all.tif"},
    {"key": "ucs2019", "source": "ucs", "year": 2019, "file": "gridpop_2019_uc.tif"},
    {"key": "ucs2024", "source": "ucs", "year": 2024, "file": "gridpop_2024_uc.tif"},
    {"key": "cen2025", "source": "census", "year": 2025, "file": "gridpop_2025_resident.tif"},
    {"key": "wp2020", "source": "worldpop", "year": 2020, "path": WORLDPOP_2020},
    {"key": "wp2025", "source": "worldpop", "year": 2025, "path": WORLDPOP_R2025A[2025]},
]

facts = {}


def fact(key, value, src, how):
    facts[key] = {"value": value, "src": src, "how": how}
    return value


def rel(p):
    p = Path(p)
    try:
        return str(p.relative_to(ROOT))
    except ValueError:
        return p.name


def jread(name):
    return json.loads((OUT / name).read_text())


# ---------------------------------------------------------------- facts

def population_facts(names):
    for year in (2019, 2024):
        s = jread(f"04_summary_{year}.json")
        src = f"output/04_summary_{year}.json"
        fact(f"reg{year}_registry", s["nhso_total"], src, "nhso_total")
        fact(f"reg{year}_placed", s["placed_nhso"], src, "placed_nhso")
        fact(f"ucs{year}_placed", s["placed"]["uc"], src, "placed.uc")
    fact("reg2024_left_out", s["nhso_total"] - s["placed_nhso"], src, "nhso_total - placed_nhso")
    fact("zones2024", s["zones"], src, "zones")
    s8 = jread("08_summary.json")
    fact("cen2025_placed", s8["resident_total"], "output/08_summary.json", "resident_total")
    fact("census2025", s8["census_total"], "output/08_summary.json", "census_total")
    fact("gap2025", s8["gap_total"], "output/08_summary.json", "gap_total")
    fact("factor_national", s8["census_total"] / s8["registered_total"], "output/08_summary.json",
         "census_total / registered_total")
    rf = pd.read_csv(VAL / "resident_factors.csv", dtype={"province": str}, index_col=0)
    rf.index = rf.index.astype(str)
    fact("factor_bangkok", float(rf.loc["10", "factor"]), "output/validation/resident_factors.csv", "factor, province 10")
    fact("factor_min", float(rf.factor.min()), "output/validation/resident_factors.csv", "min(factor)")
    fact("factor_max", float(rf.factor.max()), "output/validation/resident_factors.csv", "max(factor)")
    # the provinces at each end, named as in the boundaries the table and map use
    src = "output/validation/resident_factors.csv, dashboard/provinces.geojson"
    fact("factor_min_province", names[rf.factor.idxmin()], src, "ADM1_EN of the province with min(factor)")
    fact("factor_max_province", names[rf.factor.idxmax()], src, "ADM1_EN of the province with max(factor)")
    sm = json.loads((VAL / "summary.json").read_text())
    fact("wp2020_placed", sm["worldpop_tha_ppp_2020_UNadj_constrained_total"], "output/validation/summary.json",
         "worldpop_tha_ppp_2020_UNadj_constrained_total")
    fact("wp2025_placed", sm["worldpop_tha_pop_2025_CN_100m_R2025A_v1_total"], "output/validation/summary.json",
         "worldpop_tha_pop_2025_CN_100m_R2025A_v1_total")


def errors(pred, obs):
    e = np.nan_to_num(pred) - obs
    ape = np.abs(e) / np.maximum(obs, 1)
    return {"median_ape": 100 * np.median(ape), "mape": 100 * ape.mean(),
            "pct_rmse": 100 * np.sqrt((e ** 2).mean()) / obs.mean(),
            "r2": 1 - (e ** 2).sum() / ((obs - obs.mean()) ** 2).sum()}


def accuracy_facts():
    # Hold-out: DOPA December 2019 district totals spread to tambons, against DOPA tambon counts
    v3 = pd.read_csv(VAL / "v3_tambon_2019.csv", index_col=0)
    src = "output/validation/v3_tambon_2019.csv"
    obs = v3.dopa.to_numpy()
    fact("holdout_tambons", len(v3), src, "rows")
    for key, col in [("forest", "rf_per_building_province_cv"), ("bcount", "building_count"),
                     ("settled", "settled_area"), ("areal", "areal"), ("wp2020", "worldpop_2020")]:
        er = errors(v3[col].to_numpy(), obs)
        fact(f"holdout_{key}_median_ape", float(er["median_ape"]), src, f"median |{col} - dopa| / max(dopa, 1) x 100")
        if key in ("forest", "bcount"):
            fact(f"holdout_{key}_pct_rmse", float(er["pct_rmse"]), src, f"RMSE({col}, dopa) / mean(dopa) x 100")
        if key == "forest":
            fact("holdout_forest_r2", float(er["r2"]), src, "1 - SSE / SST")
    # Province totals against the 2025 census
    p = pd.read_csv(VAL / "province_2024.csv", dtype={"tambon": str}).set_index("tambon")
    src = "output/validation/province_2024.csv"
    fact("census_provinces", len(p), src, "rows")
    for key, col in [("reg", "nhso"), ("dopa", "dopa"), ("wp2025", "worldpop")]:
        er = errors(p[col].to_numpy(), p.census.to_numpy())
        fact(f"census_{key}_mape", float(er["mape"]), src, f"mean |{col} - census| / census x 100")
    # Registry against the house register: index of dissimilarity
    d = lambda a, b: 0.5 * np.abs(a / a.sum() - b / b.sum()).sum() * 100
    fact("d_reg_dopa_province", float(d(p.nhso, p.dopa)), src, "dissimilarity(nhso, dopa) x 100, provinces")
    t = pd.read_csv(VAL / "tambon_2024.csv", dtype={"tambon": str}).set_index("tambon")
    g = t.groupby(t.index.str[:4])[["nhso", "dopa"]].sum()
    fact("d_reg_dopa_district", float(d(g.nhso, g.dopa)), "output/validation/tambon_2024.csv",
         "dissimilarity(nhso, dopa) x 100, districts (first 4 digits)")


ACCESS_LAYERS = {"wp2020": "worldpop_2020", "wp2025": "worldpop_2025", "cen2025": "gridpop_resident_2025",
                 "reg2024": "gridpop_all_2024", "ucs2024": "gridpop_uc_2024",
                 "wp2020_census": "worldpop_2020_at_census_province_totals",
                 "bcount_census": "building_count_at_census_province_totals"}


def access_facts():
    a = pd.read_csv(VAL / "access_by_province.csv", dtype={"prov": str})
    a = a[a.network == "class_P"]
    src = "output/validation/access_by_province.csv"
    g = a.groupby("layer")[["pop", "in2"]].sum()
    for key, layer in ACCESS_LAYERS.items():
        fact(f"access2_{key}", float(100 * g.loc[layer, "in2"] / g.loc[layer, "pop"]), src,
             f"sum(in2) / sum(pop) x 100, class_P, {layer}")
    v = lambda k: facts[k]["value"]
    fact("access2_between", v("access2_wp2020") - v("access2_wp2020_census"), src,
         "worldpop_2020 - worldpop_2020_at_census_province_totals")
    fact("access2_within", v("access2_wp2020_census") - v("access2_cen2025"), src,
         "worldpop_2020_at_census_province_totals - gridpop_resident_2025")
    fact("access2_gap", v("access2_wp2020") - v("access2_cen2025"), src, "worldpop_2020 - gridpop_resident_2025")
    acc = pd.read_csv(VAL / "access.csv")
    fact("class_p_units", int(acc.loc[acc.network == "class_P", "units"].iloc[0]), "output/validation/access.csv",
         "units, class_P")


# ---------------------------------------------------------------- provinces

def province_table(names):
    p20 = pd.read_csv(VAL / "province_2019.csv", dtype={"tambon": str}).set_index("tambon")
    p24 = pd.read_csv(VAL / "province_2024.csv", dtype={"tambon": str}).set_index("tambon")
    rf = pd.read_csv(VAL / "resident_factors.csv", index_col=0)
    rf.index = rf.index.astype(str)
    a = pd.read_csv(VAL / "access_by_province.csv", dtype={"prov": str})
    a = a[a.network == "class_P"].set_index(["layer", "prov"]).within_2km_pct
    rows = []
    for code in p24.index:
        r = {"code": code, "name": names[code],
             "reg2019": float(p20.loc[code, "nhso"]), "reg2024": float(p24.loc[code, "nhso"]),
             "ucs2019": float(p20.loc[code, "uc"]), "ucs2024": float(p24.loc[code, "uc"]),
             "census2025": float(p24.loc[code, "census"]), "factor": float(rf.loc[code, "factor"]),
             "wp2020": float(p20.loc[code, "worldpop"]), "wp2025": float(p24.loc[code, "worldpop"])}
        for key in ("reg2024", "ucs2024", "cen2025", "wp2020", "wp2025"):
            r[f"access2_{key}"] = float(a.loc[(ACCESS_LAYERS[key], code)])
        rows.append(r)
    rows.sort(key=lambda r: r["name"])
    return rows


# ---------------------------------------------------------------- 1 km layers

def grid_frame():
    with rasterio.open(OUT / "gridpop_2024_all.tif") as s:
        return s.transform, (s.height, s.width)


def to_blocks_grid(path, shape):
    with rasterio.open(path) as s:
        a = np.nan_to_num(s.read(1)).astype("float64")
    h2, w2 = -(-shape[0] // BLOCK), -(-shape[1] // BLOCK)
    p = np.zeros((h2 * BLOCK, w2 * BLOCK))
    p[:shape[0], :shape[1]] = a
    return p.reshape(h2, BLOCK, w2, BLOCK).sum(axis=(1, 3))


def to_blocks_worldpop(path, T, shape):
    """WorldPop pixels summed into the grid's 1 km blocks by pixel centre (as 05_validate.py)."""
    with rasterio.open(path) as src:
        a, wt, nod = src.read(1), src.transform, src.nodata
    r, c = np.nonzero((a > 0) & (a != nod))
    v = a[r, c].astype("float64")
    lon = wt.c + (c + 0.5) * wt.a
    lat = wt.f + (r + 0.5) * wt.e
    gr = np.floor((lat - T.f) / T.e + 1e-6).astype(np.int64)
    gc = np.floor((lon - T.c) / T.a + 1e-6).astype(np.int64)
    ok = (gr >= 0) & (gr < shape[0]) & (gc >= 0) & (gc < shape[1])
    h2, w2 = -(-shape[0] // BLOCK), -(-shape[1] // BLOCK)
    b = np.zeros((h2, w2))
    np.add.at(b, (gr[ok] // BLOCK, gc[ok] // BLOCK), v[ok])
    return b, float(v[~ok].sum())


def encode(b):
    """0 = nobody; 1 = fewer than ROUND_TO people; k >= 2 = (k - 1) x ROUND_TO people."""
    code = np.where(b <= 0, 0, np.where(b < ROUND_TO, 1, np.round(b / ROUND_TO) + 1))
    assert code.max() < 65535
    return code.astype("<u2")


def province_index(geo, T, shape, codes):
    """Province of each 1 km block: the polygon under the block centre, else any polygon the block touches."""
    h2, w2 = -(-shape[0] // BLOCK), -(-shape[1] // BLOCK)
    bt = rasterio.Affine(T.a * BLOCK, 0, T.c, 0, T.e * BLOCK, T.f)
    order = {c: i + 1 for i, c in enumerate(codes)}
    shapes = [(f["geometry"], order[f["properties"]["ADM1_PCODE"][2:]]) for f in geo["features"]]
    centre = features.rasterize(shapes, out_shape=(h2, w2), transform=bt, fill=0, dtype="uint8")
    touched = features.rasterize(shapes, out_shape=(h2, w2), transform=bt, fill=0, dtype="uint8", all_touched=True)
    return np.where(centre > 0, centre, touched).astype("uint8")


def build_layers(T, shape, prov_codes, geo):
    out = DOCS / "bundle" / "grid"
    out.mkdir(parents=True, exist_ok=True)
    # drop layer files of earlier builds that no layer produces now (the early year moved to 2019 on 26 Nov 2026)
    for old in out.glob("*.u16.gz"):
        if old.name.split(".")[0] not in {L["key"] for L in LAYERS}:
            old.unlink()
    meta = {"block_deg": T.a * BLOCK, "lon0": T.c, "lat0": T.f,
            "rows": -(-shape[0] // BLOCK), "cols": -(-shape[1] // BLOCK),
            "round_to": ROUND_TO, "layers": {}}
    for L in LAYERS:
        if "file" in L:
            path = OUT / L["file"]
            b = to_blocks_grid(path, shape)
        else:
            path = L["path"]
            b, outside = to_blocks_worldpop(path, T, shape)
            assert outside == 0, f"{path.name}: {outside} people outside the grid"
        code = encode(b)
        (out / f"{L['key']}.u16.gz").write_bytes(gzip.compress(code.tobytes(), 9, mtime=0))
        shown = np.where(code >= 2, (code.astype("int64") - 1) * ROUND_TO, 0)
        meta["layers"][L["key"]] = {"file": f"bundle/grid/{L['key']}.u16.gz", "cells": int((code > 0).sum()),
                                    "cells_under": int((code == 1).sum()), "shown_sum": int(shown.sum()),
                                    "source_file": Path(path).name}
        print(f"  {L['key']}: {int((code > 0).sum()):,} cells, total {b.sum():,.0f}")
    pidx = province_index(geo, T, shape, prov_codes)
    (out / "province.u8.gz").write_bytes(gzip.compress(pidx.tobytes(), 9, mtime=0))
    meta["province_file"] = "bundle/grid/province.u8.gz"
    meta["province_codes"] = prov_codes
    return meta


# ---------------------------------------------------------------- page

def fmt(v, kind):
    if kind == "int":
        return f"{round(v):,}"
    if kind == "m2":
        return f"{v / 1e6:.2f} million"
    if kind == "pct1":
        return f"{v:.1f}%"
    if kind == "pt1":
        return f"{v:.1f}"
    if kind == "dec2":
        return f"{v:.2f}"
    if kind == "dec3":
        return f"{v:.3f}"
    if kind == "raw":
        return str(v)
    raise ValueError(kind)


SPAN = re.compile(r'<span data-f="([a-z0-9_]+)" data-fmt="([a-z0-9]+)"></span>')
# Charts: a bar's length (--w) on 0..data-max; a dot's position (--x), or a chart's guide line (--g),
# on data-min..data-max. Axis labels are not typed into the template: an empty
# <span data-scale="N" data-unit="%"></span> gets "N%" here, and the checker ties N to its chart's ends.
BAR = re.compile(r'data-bar="([a-z0-9_]+)" data-max="([\d.]+)"')
DOT = re.compile(r'data-(dot|guide)="([a-z0-9_]+)" data-min="([\d.]+)" data-max="([\d.]+)"')
SCALE = re.compile(r'data-scale="([\d.]+)" data-unit="([^"<]*)"></span>')


def render(template):
    used = set()

    def span(m):
        key, kind = m.group(1), m.group(2)
        if key not in facts:
            raise KeyError(f"index.html uses an unknown fact: {key}")
        used.add(key)
        return f'<span data-f="{key}" data-fmt="{kind}">{html.escape(fmt(facts[key]["value"], kind))}</span>'

    def bar(m):
        key, mx = m.group(1), float(m.group(2))
        used.add(key)
        v = facts[key]["value"]
        if not 0 <= v <= mx:
            raise ValueError(f"bar {key} = {v} lies outside its chart's scale 0-{mx:g}")
        return f'{m.group(0)} style="--w:{100 * v / mx:.2f}%"'

    def dot(m):
        what, key, lo, hi = m.group(1), m.group(2), float(m.group(3)), float(m.group(4))
        used.add(key)
        v = facts[key]["value"]
        if not lo <= v <= hi:
            raise ValueError(f"{what} {key} = {v} lies outside its chart's axis {lo:g}-{hi:g}")
        var = "--x" if what == "dot" else "--g"
        return f'{m.group(0)} style="{var}:{100 * (v - lo) / (hi - lo):.2f}%"'

    def scale(m):
        return f'data-scale="{m.group(1)}" data-unit="{m.group(2)}">{float(m.group(1)):g}{html.escape(m.group(2))}</span>'

    out = SCALE.sub(scale, DOT.sub(dot, BAR.sub(bar, SPAN.sub(span, template))))
    unused = sorted(set(facts) - used)
    return out, unused


def main():
    T, shape = grid_frame()
    geo = json.loads((SRC / "provinces.geojson").read_text())
    names = {f["properties"]["ADM1_PCODE"][2:]: f["properties"]["ADM1_EN"] for f in geo["features"]}

    population_facts(names)
    accuracy_facts()
    access_facts()
    fact("built", dt.date.today().strftime("%-d %B %Y"), "build date", "date of this build")

    rows = province_table(names)
    prov_codes = [r["code"] for r in rows]
    (DOCS / "bundle").mkdir(parents=True, exist_ok=True)
    print("1 km layers")
    meta = build_layers(T, shape, prov_codes, geo)
    for L in LAYERS:
        meta["layers"][L["key"]].update({"source": L["source"], "year": L["year"],
                                          "total": facts[f"{L['key']}_placed"]["value"]})

    (DOCS / "bundle" / "grid" / "meta.json").write_text(json.dumps(meta, indent=1))
    (DOCS / "bundle" / "provinces.json").write_text(json.dumps(rows, indent=0))
    cols = ["code", "name", "reg2019", "reg2024", "ucs2019", "ucs2024", "census2025", "factor", "wp2020", "wp2025",
            "access2_reg2024", "access2_ucs2024", "access2_cen2025", "access2_wp2020", "access2_wp2025"]
    df = pd.DataFrame(rows)[cols]
    for c in ["reg2019", "reg2024", "ucs2019", "ucs2024", "census2025", "wp2020", "wp2025"]:
        df[c] = df[c].round().astype("int64")
    df["factor"] = df.factor.round(4)
    for c in cols[10:]:
        df[c] = df[c].round(2)
    df.to_csv(DOCS / "bundle" / "provinces.csv", index=False)
    shutil.copyfile(SRC / "provinces.geojson", DOCS / "bundle" / "provinces.geojson")
    (DOCS / "bundle" / "facts.json").write_text(json.dumps(facts, indent=1))

    page, unused = render((SRC / "index.html").read_text())
    (DOCS / "index.html").write_text(page)
    for f in ("app.js", "style.css"):
        shutil.copyfile(SRC / f, DOCS / f)
    print(f"docs/index.html: {len(facts) - len(unused)} facts on the page"
          + (f"; in facts.json only (charts, table or tooltips): {', '.join(unused)}" if unused else ""))


if __name__ == "__main__":
    main()
