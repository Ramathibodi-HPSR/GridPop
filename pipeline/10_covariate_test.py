"""Step 10: do night-time lights or built-up volume place people better? 25 Nov 2026.

Percy asked to try night-time lights (Heimdall H17). WorldPop's covariate
archive has them on this 3" grid, so no VIIRS account is needed, and it has
GHSL built-up volume as well, which may help where tall buildings hold many
people per footprint:
  ntl                 VIIRS night-time lights, gas flares filtered (2020, also
                      for the 2019 counts since 26 Nov 2026; 2023, the latest
                      year, for the 2024 model)
  bvol, bvol_per_b    GHSL built-up volume (m3) in the cell, and per building

Each is added to the 17 covariates of step 2 on its own, then both together,
one change at a time against the same baseline. The tests are those of steps 5
and 9, with forests fitted with whole provinces held out:
  district -> tambon, province -> tambon, Bangkok -> khwaeng (the years of
  config.YEARS: 2019 and 2024 since 26 Nov 2026, 2020 and 2024 before)
Every set is fitted under N_SEEDS random seeds with the same folds (GroupKFold
does not shuffle), so the spread across seeds is the forest's own randomness,
and each set's mean can be set against the baseline's mean and spread. The
first run (12:13) refitted only the baseline under one extra seed; Heimdall
(V3, V5) found one draw too weak a yardstick. The district test is also broken
down by quintile of footprint density, to see where any gain comes from.

Output: output/validation/covariate_test.json (each seed, and a summary per test)
"""
import json
import importlib
import time

import numpy as np
import pandas as pd
import rasterio
from rasterio.windows import Window

from config import BANGKOK, BUILT_VOLUME, GRID_TIF, INTERIM, NIGHT_LIGHTS, OUT, SEED, YEARS

w3 = importlib.import_module("03_weights")
v = importlib.import_module("05_validate")
h = importlib.import_module("09_holdout_extra")

# Written before the first run (25 Nov 2026, 11:5x), so the result can be checked against it
PREDICTED = {
    "ntl": "district->tambon median APE better by under 1 point; gain in rural tambons, "
           "none or a loss in the densest (lit commerce with few residents)",
    "bvol": "small gain, mostly in Bangkok khwaeng and the densest quintile (tall buildings)",
}
SETS = {"base": [], "ntl": ["ntl"], "bvol": ["bvol", "bvol_per_b"], "ntl+bvol": ["ntl", "bvol", "bvol_per_b"]}
N_SEEDS = 5
SCORES = ["median_APE", "pct_RMSE", "MAPE", "R2", "D"]
TESTS = ["district_to_tambon", "province_to_tambon", "bangkok_city_to_khwaeng"]
OUTFILE = OUT / "validation" / "covariate_test.json"


def read_at_cells(path, T, shape, cell):
    """Values at the settled cells of a raster on the same 3" lattice as the
    grid (its extent may differ). Nodata becomes NaN."""
    with rasterio.open(path) as src:
        S = src.transform
        assert abs(S.a - T.a) < 1e-9 and abs(S.e - T.e) < 1e-9, (path.name, S)
        dc, dr = (T.c - S.c) / S.a, (T.f - S.f) / S.e
        assert abs(dc - round(dc)) < 0.01 and abs(dr - round(dr)) < 0.01, (path.name, dc, dr)
        a = src.read(1, window=Window(round(dc), round(dr), shape[1], shape[0]),
                     boundless=True, fill_value=src.nodata if src.nodata is not None else np.nan)
        nodata = src.nodata
    out = a.ravel()[cell].astype("float32")
    if nodata is not None:
        out[out == nodata] = np.nan
    return out, (round(dc), round(dr))


def summarise(out):
    """Per test and set: mean, sd, min and max over seeds of each score, and
    the change of the mean from the baseline's mean (negative is better for
    errors, positive for R2)."""
    summ = {}
    for year in YEARS:
        for test in TESTS:
            key = f"{test}_{year}"
            base = out[key]["base"]
            summ[key] = {}
            for name, by_seed in out[key].items():
                d = {}
                for sc in SCORES:
                    x = np.array([r[sc] for r in by_seed.values()])
                    b = np.array([r[sc] for r in base.values()])
                    d[sc] = {"mean": round(float(x.mean()), 3), "sd": round(float(x.std(ddof=1)), 3),
                             "min": round(float(x.min()), 3), "max": round(float(x.max()), 3),
                             "change_from_base": round(float(x.mean() - b.mean()), 3)}
                summ[key][name] = d
    return summ


def main():
    with rasterio.open(GRID_TIF) as src:
        T, shape = src.transform, (src.height, src.width)
    tambons = pd.read_parquet(INTERIM / "tambons.parquet")
    by_idx = tambons.set_index("idx")
    settled = pd.read_parquet(INTERIM / "settled.parquet")
    cell = settled.cell.to_numpy()
    cov = pd.read_parquet(INTERIM / "covariates.parquet")
    dopa_all = pd.read_parquet(INTERIM / "dopa_tambon.parquet")
    tam_of_cell = by_idx.tambon.reindex(settled.idx.to_numpy()).to_numpy()
    dist_of_cell = pd.Series(tam_of_cell).str[:4].to_numpy()
    prov_of_cell = pd.Series(tam_of_cell).str[:2].to_numpy()
    area = w3.cell_area(settled, tambons)
    base = w3.base_measure(cov, area, "per_building")
    # Footprint density of each tambon (m2 of buildings per km2), for the breakdown
    dens = (pd.Series(cov.barea.to_numpy()).groupby(tam_of_cell).sum()
            / by_idx.set_index("tambon").area_km2)
    out = {"predicted_before_run": PREDICTED, "n_seeds": N_SEEDS, "seeds": [SEED + k for k in range(N_SEEDS)],
           "files": {}}

    for year in YEARS:
        dopa = dopa_all[dopa_all.year == year]
        bad = set(dopa.loc[~dopa.in_polygons & (dopa["pop"] > 0), "tambon"].str[:4])
        obs = dopa[dopa.in_polygons & ~dopa.tambon.str[:4].isin(bad)].set_index("tambon")["pop"]
        keep = pd.Series(tam_of_cell).isin(obs.index).to_numpy()
        quint = pd.qcut(dens.reindex(obs.index), 5, labels=["q1_sparse", "q2", "q3", "q4", "q5_dense"]).to_numpy()

        ntl, off_n = read_at_cells(NIGHT_LIGHTS[year], T, shape, cell)
        bvol, off_v = read_at_cells(BUILT_VOLUME[year], T, shape, cell)
        extra = {"ntl": ntl, "bvol": bvol, "bvol_per_b": bvol / np.maximum(cov.bcount.to_numpy(), 1)}
        out["files"][year] = {
            "ntl": NIGHT_LIGHTS[year].name, "ntl_offset_cols_rows": off_n,
            "bvol": BUILT_VOLUME[year].name, "bvol_offset_cols_rows": off_v,
            "settled_cells_missing": {k: round(float(np.isnan(x).mean()), 5) for k, x in extra.items()},
            "settled_cells_zero": {k: round(float((x == 0).mean()), 4) for k, x in extra.items()},
        }

        tests = [("district_to_tambon", dist_of_cell, obs.index.str[:4], np.ones(len(obs), bool)),
                 ("province_to_tambon", prov_of_cell, obs.index.str[:2], np.ones(len(obs), bool)),
                 ("bangkok_city_to_khwaeng", prov_of_cell, obs.index.str[:2], obs.index.str[:2] == BANGKOK)]
        runs = [(name, cols, SEED + k) for name, cols in SETS.items() for k in range(N_SEEDS)]
        for name, cols, seed in runs:
            t0 = time.time()
            c = cov.assign(**{k: extra[k] for k in cols})
            c = c.fillna(c.median())
            w = h.cv_weights(c, settled, tambons, dopa[dopa.in_polygons], base, area, prov_of_cell, bad, seed=seed)
            for test, key_cell, key_obs, sel in tests:
                totals = obs.groupby(key_obs).sum()
                pred = np.nan_to_num(h.spread_to_tambons(w, key_cell, tam_of_cell, totals, obs.index, keep).to_numpy())
                res = v.errors(pred[sel], obs.to_numpy()[sel])
                if test == "district_to_tambon":
                    ape = pd.Series(100 * np.abs(pred - obs.to_numpy()) / np.maximum(obs.to_numpy(), 1))
                    res["median_APE_by_density"] = ape.groupby(quint).median().round(2).to_dict()
                out.setdefault(f"{test}_{year}", {}).setdefault(name, {})[str(seed)] = res
            if seed == SEED:
                # Out-of-bag fit on all tambons (random tambons left out, not whole provinces)
                Xt, yt = w3.training_table(c, settled, tambons, dopa[dopa.in_polygons], target="per_building")
                Xt = Xt[~Xt.index.str[:4].isin(bad)]
                m = w3.fit(Xt, yt.reindex(Xt.index), seed=seed)
                imp = dict(zip(Xt.columns, m.feature_importances_.round(4)))
                out.setdefault(f"importance_{year}", {})[name] = {
                    "oob_r2": round(m.oob_score_, 4), **{k: float(imp[k]) for k in cols},
                    "rank": {k: int(sorted(imp, key=lambda z: -imp[z]).index(k)) + 1 for k in cols}}
            print(f"{year} {name:9s} seed {seed} " + " ".join(
                f"{t.split('_')[0]} {out[f'{t}_{year}'][name][str(seed)]['median_APE']:.2f}" for t in TESTS)
                + f" ({time.time() - t0:.0f} s)", flush=True)
            OUTFILE.write_text(json.dumps(out, indent=1, default=float))

    out["summary"] = summarise(out)
    OUTFILE.write_text(json.dumps(out, indent=1, default=float))
    for key, sets in out["summary"].items():
        print(key)
        print(pd.DataFrame({n: {f"{sc}_{s}": d[sc][s] for sc in ("median_APE", "pct_RMSE") for s in ("mean", "sd", "change_from_base")}
                            for n, d in sets.items()}).T.to_string())


if __name__ == "__main__":
    main()
