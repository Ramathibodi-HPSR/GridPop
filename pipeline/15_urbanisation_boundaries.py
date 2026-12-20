"""Step 15: do the urbanisation shares place people better on OCHA tambons? 20 Dec 2026.

Reviewer comment (team comments on draft 4.1, item 29; Percy's choice 29c on
20 Dec 2026): the seven Degree of Urbanisation shares of step 2 come from JRC's
GHS-DUC R2023A table, which JRC publishes only for GADM 4.1 units (GHSL Data
Package 2023, pp. 62 and 73). GADM has 5,924 tambons against OCHA's 7,429, so
about a third of OCHA tambons share their value with a neighbour, and 168 of
Bangkok's 173 khwaeng carry their whole khet's value.

This step recomputes the shares the way GHS-DUC does (share of GHS-POP
population in each GHS-SMOD class, epoch 2025, 1 km), on GADM to check the
method against JRC's file, and on OCHA tambons. The shares are population
weighted; each 1 km cell is split 5 x 5 so a cell's people are shared between
the units it straddles.

Three covariate sets, each with night-time lights as in production (step 3):
  base       JRC's GHS-DUC shares on GADM (production)
  gadm_ours  our recomputation on GADM (checks the method)
  ocha_ours  our recomputation on OCHA tambons (only the boundaries change)
The tests, seeds and folds are those of step 10 (district -> tambon,
province -> tambon, Bangkok -> khwaeng; 2019 and 2024; 5 seeds).

Inputs (downloaded 20 Dec 2026 with Percy's yes, not in git):
  data/gridded_pop/covariates/GHS_SMOD/E2025/GHS_SMOD_E2025_GLOBE_R2023A_54009_1000_V2_0.tif
  data/gridded_pop/covariates/GHS_POP_E2025/tif/GHS_POP_E2025_GLOBE_R2023A_54009_1000_V1_0_R{7-9}_C{28-29}.tif
Output: output/validation/urbanisation_boundaries.json,
        data/interim/duc_shares_ours.parquet (shares per GADM unit and per OCHA tambon)
"""
import glob
import importlib
import json
import time

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from rasterio.features import rasterize
from rasterio.merge import merge
from rasterio.transform import Affine
from rasterio.windows import from_bounds

from config import BANGKOK, DUC_SHP, GRID_TIF, INTERIM, NIGHT_LIGHTS, OUT, RAW, SEED, YEARS

w3 = importlib.import_module("03_weights")
v = importlib.import_module("05_validate")
h = importlib.import_module("09_holdout_extra")
c10 = importlib.import_module("10_covariate_test")

COV = RAW / "covariates"
SMOD_TIF = COV / "GHS_SMOD" / "E2025" / "GHS_SMOD_E2025_GLOBE_R2023A_54009_1000_V2_0.tif"
POP_TIFS = sorted(glob.glob(str(COV / "GHS_POP_E2025" / "tif" / "GHS_POP_E2025_*.tif")))
DUC_COLS = ["UCentre_sh", "DUC_share", "SDUC_share", "SUrb_share", "RC_share", "LDR_share", "VLDR_share"]
COV_COLS = ["duc_" + c.split("_")[0].lower() for c in DUC_COLS]  # as step 2 names them
SMOD_CODES = [30, 23, 22, 21, 13, 12, 11]  # same order as DUC_COLS
SPLIT = 5
N_SEEDS = 5
TESTS = c10.TESTS
OUTFILE = OUT / "validation" / "urbanisation_boundaries.json"
SHARES = INTERIM / "duc_shares_ours.parquet"

# Written before the first run (20 Dec 2026, 15:47), so the result can be checked against it
PREDICTED = {
    "gadm_ours": "within the seed spread of base on every test (about 0.2 points of median APE): "
                 "the recomputation stands in for JRC's file",
    "ocha_ours": "district->tambon and province->tambon median APE better by under 0.4 points; "
                 "Bangkok khwaeng better by 0.5 to 1.5 points, since GADM gives each khet one value",
}


def shares(geoms):
    """Population share in each SMOD class for each polygon (rows in input order;
    NaN where a polygon holds no GHS-POP population)."""
    pop, PT = merge([rasterio.open(p) for p in POP_TIFS])
    pop = pop[0].astype("float64")
    pop[pop < 0] = 0
    with rasterio.open(SMOD_TIF) as s:
        win = from_bounds(PT.c, PT.f + PT.e * pop.shape[0], PT.c + PT.a * pop.shape[1], PT.f,
                          s.transform).round_offsets().round_lengths()
        smod = s.read(1, window=win)
        ST = s.window_transform(win)
    assert smod.shape == pop.shape and abs(ST.c - PT.c) < 1 and abs(ST.f - PT.f) < 1
    p = np.repeat(np.repeat(pop, SPLIT, 0), SPLIT, 1) / SPLIT ** 2
    c = np.repeat(np.repeat(smod, SPLIT, 0), SPLIT, 1)
    ids = rasterize(zip(geoms.to_crs("ESRI:54009"), np.arange(1, len(geoms) + 1)), out_shape=p.shape,
                    transform=PT * Affine.scale(1 / SPLIT), fill=0, dtype="int32")
    m = ids > 0
    out = np.column_stack([np.bincount(ids[m], weights=p[m] * (c[m] == k), minlength=len(geoms) + 1)
                           for k in SMOD_CODES])[1:]
    tot = out.sum(1, keepdims=True)
    return np.divide(out, tot, out=np.full_like(out, np.nan), where=tot > 0)


def main():
    duc = gpd.read_file(DUC_SHP)
    if duc.crs is None:
        duc = duc.set_crs("EPSG:4326")
    duc = duc.reset_index(drop=True)
    ocha = gpd.read_parquet(INTERIM / "tambons_geo.parquet").reset_index(drop=True)

    # 1. Recompute, and check against JRC's own file on GADM
    t0 = time.time()
    sh_g, sh_o = shares(duc.geometry), shares(ocha.geometry)
    jrc = duc[DUC_COLS].fillna(0).to_numpy()
    ok = ~np.isnan(sh_g).any(1)
    d = np.abs(sh_g[ok] - jrc[ok]).max(1)
    check = {"gadm_units": int(len(duc)), "gadm_units_with_population": int(ok.sum()),
             "max_abs_diff_median": round(float(np.median(d)), 4), "max_abs_diff_mean": round(float(d.mean()), 4),
             "share_units_within_0.01": round(float((d < 0.01).mean()), 4),
             "share_units_within_0.05": round(float((d < 0.05).mean()), 4),
             "ocha_tambons": int(len(ocha)), "ocha_tambons_without_population": int(np.isnan(sh_o).any(1).sum())}
    print(json.dumps(check), f"({time.time() - t0:.0f} s)", flush=True)
    pd.concat([pd.DataFrame(sh_g, columns=COV_COLS).assign(layer="gadm", unit=duc.GID_3),
               pd.DataFrame(sh_o, columns=COV_COLS).assign(layer="ocha", unit=ocha.tambon)]).to_parquet(SHARES)

    # 2. Covariates at the settled cells
    with rasterio.open(GRID_TIF) as src:
        T, shape = src.transform, (src.height, src.width)
    tambons = pd.read_parquet(INTERIM / "tambons.parquet")
    by_idx = tambons.set_index("idx")
    settled = pd.read_parquet(INTERIM / "settled.parquet")
    cell = settled.cell.to_numpy()
    cov = pd.read_parquet(INTERIM / "covariates.parquet")
    gidx = rasterize(zip(duc.geometry, duc.index + 1), out_shape=shape, transform=T, fill=0,
                     dtype="int32").ravel()[cell]  # as in step 2
    tab_g = np.vstack([np.full((1, 7), np.nan), sh_g]).astype("float32")
    alt = {"gadm_ours": pd.DataFrame(tab_g[gidx], columns=COV_COLS)}
    tam_of_cell = by_idx.tambon.reindex(settled.idx.to_numpy()).to_numpy()
    tab_o = pd.DataFrame(sh_o, columns=COV_COLS, index=ocha.tambon).astype("float32")
    alt["ocha_ours"] = tab_o.reindex(tam_of_cell).reset_index(drop=True)
    check["settled_cells_missing"] = {k: round(float(a.isna().any(axis=1).mean()), 5) for k, a in alt.items()}
    check["settled_cells_missing"]["base"] = round(float(cov[COV_COLS].isna().any(axis=1).mean()), 5)

    # 3. Tests, as in step 10
    dopa_all = pd.read_parquet(INTERIM / "dopa_tambon.parquet")
    dist_of_cell = pd.Series(tam_of_cell).str[:4].to_numpy()
    prov_of_cell = pd.Series(tam_of_cell).str[:2].to_numpy()
    area = w3.cell_area(settled, tambons)
    base = w3.base_measure(cov, area, "per_building")
    out = {"predicted_before_run": PREDICTED, "check_against_jrc": check, "n_seeds": N_SEEDS,
           "seeds": [SEED + k for k in range(N_SEEDS)], "smod": SMOD_TIF.name,
           "pop": [p.split("/")[-1] for p in POP_TIFS], "split": SPLIT}
    for year in YEARS:
        dopa = dopa_all[dopa_all.year == year]
        bad = set(dopa.loc[~dopa.in_polygons & (dopa["pop"] > 0), "tambon"].str[:4])
        obs = dopa[dopa.in_polygons & ~dopa.tambon.str[:4].isin(bad)].set_index("tambon")["pop"]
        keep = pd.Series(tam_of_cell).isin(obs.index).to_numpy()
        ntl, _ = c10.read_at_cells(NIGHT_LIGHTS[year], T, shape, cell)
        tests = [("district_to_tambon", dist_of_cell, obs.index.str[:4], np.ones(len(obs), bool)),
                 ("province_to_tambon", prov_of_cell, obs.index.str[:2], np.ones(len(obs), bool)),
                 ("bangkok_city_to_khwaeng", prov_of_cell, obs.index.str[:2], obs.index.str[:2] == BANGKOK)]
        for name in ["base", "gadm_ours", "ocha_ours"]:
            c = cov.assign(ntl=ntl)
            if name != "base":
                c[COV_COLS] = alt[name].to_numpy()
            c = c.fillna(c.median())
            for k in range(N_SEEDS):
                t0, seed = time.time(), SEED + k
                w = h.cv_weights(c, settled, tambons, dopa[dopa.in_polygons], base, area, prov_of_cell, bad, seed=seed)
                for test, key_cell, key_obs, sel in tests:
                    totals = obs.groupby(key_obs).sum()
                    pred = np.nan_to_num(h.spread_to_tambons(w, key_cell, tam_of_cell, totals, obs.index, keep).to_numpy())
                    out.setdefault(f"{test}_{year}", {}).setdefault(name, {})[str(seed)] = v.errors(pred[sel], obs.to_numpy()[sel])
                if seed == SEED:
                    Xt, yt = w3.training_table(c, settled, tambons, dopa[dopa.in_polygons], target="per_building")
                    Xt = Xt[~Xt.index.str[:4].isin(bad)]
                    m = w3.fit(Xt, yt.reindex(Xt.index), seed=seed)
                    imp = dict(zip(Xt.columns, m.feature_importances_.round(4)))
                    out.setdefault(f"importance_{year}", {})[name] = {
                        "oob_r2": round(m.oob_score_, 4), "urbanisation_total": round(float(sum(imp[k] for k in COV_COLS)), 4)}
                print(f"{year} {name:9s} seed {seed} " + " ".join(
                    f"{t.split('_')[0]} {out[f'{t}_{year}'][name][str(seed)]['median_APE']:.2f}" for t in TESTS)
                    + f" ({time.time() - t0:.0f} s)", flush=True)
                OUTFILE.write_text(json.dumps(out, indent=1, default=float))
    out["summary"] = c10.summarise(out)
    OUTFILE.write_text(json.dumps(out, indent=1, default=float))
    for key, sets in out["summary"].items():
        print(key)
        print(pd.DataFrame({n: {f"{sc}_{s}": d[sc][s] for sc in ("median_APE", "pct_RMSE") for s in ("mean", "sd", "change_from_base")}
                            for n, d in sets.items()}).T.to_string())


if __name__ == "__main__":
    main()
