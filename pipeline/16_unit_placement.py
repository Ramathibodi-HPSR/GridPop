"""Step 16: does the rule for units without a usable coordinate change the access results? (23 Dec 2026)

(a) Shares within 1, 2 and 5 km of a class P unit under four rules for the units
    whose registry coordinate is missing or off: at WorldPop 2020's centre of
    population (PC-Map's rule, used until 23 Dec 2026), left out, at the building
    centre of the tambon (step 6), and at the centre of the census-adjusted layer.
(b) A hidden-location test. The units with a registry coordinate are taken as the
    truth. In each draw the location of 14.1% of them, health centres only, is
    hidden and replaced under three rules, and the shares are compared with those
    of the true locations. Every fifth cell is used, to keep the test short.

Output: output/validation/unit_placement.json
"""
import importlib
import json
import sys

import numpy as np
import pandas as pd
import rasterio
from scipy.spatial import cKDTree

import placement
from config import CENSUS_2025, FACILITIES, GRID_TIF, INTERIM, OUT, SEED, WORLDPOP_R2025A

a6 = importlib.import_module("06_access")
v = a6.v
KMS, DRAWS, STEP = (1, 2, 5), 25, 5
HEALTH_CENTRE = "สถานีอนามัย|อปท"   # sub_type_name of subdistrict health centres, MoPH and transferred


def main():
    with rasterio.open(GRID_TIF) as src:
        T, shape = src.transform, (src.height, src.width)
    with rasterio.open(INTERIM / "tambon_idx.tif") as src:
        tidx = src.read(1).ravel()
    tambons = pd.read_parquet(INTERIM / "tambons.parquet")
    tb = tambons.set_index("idx")
    settled = pd.read_parquet(INTERIM / "settled.parquet")
    a = pd.read_parquet(INTERIM / "alloc_2024.parquet")
    bc = pd.read_parquet(INTERIM / "covariates.parquet", columns=["bcount"]).bcount.to_numpy().astype(float)
    res = pd.read_parquet(INTERIM / "resident_2025.parquet").resident.to_numpy().astype(float)
    c = settled.cell.to_numpy()
    lon, lat = T.c + (c % shape[1] + 0.5) * T.a, T.f + (c // shape[1] + 0.5) * T.e
    idx = settled.idx.to_numpy()
    prov = tb.province.reindex(idx).to_numpy()
    census = pd.read_csv(CENSUS_2025, dtype={"province": str}).set_index("province")["pop"]

    def wp(path):
        k, x = v.worldpop_on_grid(shape, T, path)
        pv = tb.province.reindex(tidx[k]).fillna("NA").to_numpy()
        cen = x * (census / pd.Series(x).groupby(pv).sum()).reindex(pv).fillna(0).to_numpy()
        return T.c + (k % shape[1] + 0.5) * T.a, T.f + (k // shape[1] + 0.5) * T.e, x, cen, tidx[k]

    wps = {"worldpop_2020": wp(v.WORLDPOP_2020), "worldpop_2025": wp(WORLDPOP_R2025A[2025])}
    pts = {"own": (lon, lat), **{k: w[:2] for k, w in wps.items()}}
    layers = {"building_count_at_census": ("own", bc * (census / pd.Series(bc).groupby(prov).sum()).reindex(prov).to_numpy()),
              "gridpop_all_2024": ("own", (a.uc + a.stp + a.other).to_numpy()), "gridpop_uc_2024": ("own", a.uc.to_numpy()),
              "gridpop_resident_2025": ("own", res)}
    for k, w in wps.items():
        layers[k], layers[f"{k}_at_census"] = (k, w[2]), (k, w[3])

    f = pd.read_csv(FACILITIES, low_memory=False)
    f = f[(f.in_2026 == True) & (f.public_access == True) & (f.class_z_2026 != True) & f.lon.notna() & (f.type_2026 == "P")]
    ok = placement.has_registry_xy(f)
    cen_b = placement.centres(bc, lon, lat, idx, tambons)
    cen_r = placement.centres(res, lon, lat, idx, tambons)
    w20 = wps["worldpop_2020"]
    inside = w20[4] > 0 if (w20[4] <= 0).any() else np.ones(len(w20[4]), bool)
    cen_w = placement.centres(w20[2][inside], w20[0][inside], w20[1][inside], w20[4][inside], tambons)

    def shares(ff, step=1):
        tree = cKDTree(a6.unit_xyz(ff.lon.to_numpy(), ff.lat.to_numpy()))
        d = {k: a6.nearest_km(tree, x[::step], y[::step]) for k, (x, y) in pts.items()}
        return {l: {km: float(100 * p[::step][d[k] <= km].sum() / p[::step].sum()) for km in KMS} for l, (k, p) in layers.items()}

    rules = {"worldpop_2020_centre": f, "left_out": f[ok], "building_centre": placement.place(f, cen_b), "census_adjusted_centre": placement.place(f, cen_r)}
    A = {k: shares(x) for k, x in rules.items()}
    gap = {k: {km: {"total": s["worldpop_2020"][km] - s["gridpop_resident_2025"][km],
                    "placement_wp2020": s["worldpop_2020_at_census"][km] - s["gridpop_resident_2025"][km],
                    "placement_wp2025": s["worldpop_2025_at_census"][km] - s["gridpop_resident_2025"][km]} for km in KMS} for k, s in A.items()}
    print("a done", flush=True)

    known = f[ok].reset_index(drop=True)
    code = known.catm6.astype(str).str.replace(r"\.0$", "", regex=True).str.zfill(6)
    hc = np.flatnonzero(known.sub_type_name.str.contains(HEALTH_CENTRE).fillna(False)
                        & code.isin(cen_b[6].index) & code.isin(cen_w[6].index))
    n_hide = int(round((~ok).mean() * len(known)))
    truth = shares(known, STEP)
    rng = np.random.default_rng(SEED)
    err = []
    for i in range(DRAWS):
        m = rng.choice(hc, n_hide, replace=False)
        hid = known.copy()
        hid.loc[m, "xy_source"] = "hidden"
        for rule, ff in (("worldpop_2020_centre", placement.place(hid, cen_w)), ("building_centre", placement.place(hid, cen_b)), ("left_out", known.drop(index=m))):
            s = shares(ff, STEP)
            err.append({"draw": i, "rule": rule, **{l: s[l][2] - truth[l][2] for l in layers}})
    E = pd.DataFrame(err)
    E["placement_wp2020"] = E.worldpop_2020_at_census - E.gridpop_resident_2025
    E["placement_wp2025"] = E.worldpop_2025_at_census - E.gridpop_resident_2025
    hidden = known.iloc[hc]
    moved = placement.place(hidden.assign(xy_source="hidden"), cen_b)
    off = a6.unit_xyz(hidden.lon.to_numpy(), hidden.lat.to_numpy()) - a6.unit_xyz(moved.lon.to_numpy(), moved.lat.to_numpy())
    off = 2 * np.arcsin(np.linalg.norm(off, axis=1) / 2) * 6371.0088
    out = {"units": len(f), "without_registry_coordinate": int((~ok).sum()), "from_2025_list": int((f.xy_source == "registry_2025-11-29").sum()),
           "health_centres": int(f.sub_type_name.str.contains(HEALTH_CENTRE).sum()),
           "a_shares_pct": A, "a_gaps_points": gap,
           "b_hidden_location": {"known_units": len(known), "hidden_per_draw": n_hide, "draws": DRAWS, "cells": f"every {STEP}th",
                                 "km_true_site_to_building_centre": {"median": float(np.median(off)), "p75": float(np.percentile(off, 75))},
                                 "mean_error_points_2km": E.groupby("rule").mean(numeric_only=True).drop(columns="draw").round(3).to_dict("index"),
                                 "sd_error_points_2km": E.groupby("rule").std(numeric_only=True).drop(columns="draw").round(3).to_dict("index")}}
    (OUT / "validation" / "unit_placement.json").write_text(json.dumps(out, indent=1, ensure_ascii=False))
    print(json.dumps(out, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
