"""Step 9: hold-out tests added after review (Heimdall H18, H29), 25 Nov 2026.

V3b  province totals spread to tambons (the step that places other rights and
     all of Bangkok), DOPA of the early year (December 2019 since 26 Nov 2026;
     2020 before), forest fitted with whole provinces held out
V3c  Bangkok's total spread over the whole city to its khwaeng (the same year)
V3d  district totals spread to tambons with DOPA 2024, against WorldPop
     R2025A 2025, which shares the grid's building footprints

Each test compares the cross-validated forest (people per building), building
counts alone and, where it exists, WorldPop rescaled to the same totals.

Output: output/validation/holdout_extra.json, and holdout_extra_tambon.csv (each
test's tambon predictions and house-register counts, unrounded; since 26 Nov 2026)
"""
import json

import numpy as np
import pandas as pd
import rasterio
from sklearn.model_selection import GroupKFold

from config import BANGKOK, EARLY, GRID_TIF, INTERIM, OUT, SEED, WORLDPOP_R2025A
import importlib

w3 = importlib.import_module("03_weights")
v = importlib.import_module("05_validate")


def cv_weights(cov, settled, tambons, dopa, base, area, prov_of_cell, bad, seed=SEED):
    """Forest weights for every cell, each province predicted by a forest that
    never saw it (5 folds of whole provinces)."""
    Xt, yt = w3.training_table(cov, settled, tambons, dopa, target="per_building")
    Xt = Xt[~Xt.index.str[:4].isin(bad)]
    yt = yt.reindex(Xt.index)
    w = np.zeros(len(cov), "float32")
    for tr, te in GroupKFold(n_splits=5).split(Xt, yt, Xt.index.str[:2]):
        m = w3.fit(Xt.iloc[tr], yt.iloc[tr], seed=seed)
        held = np.isin(prov_of_cell, Xt.index[te].str[:2].unique())
        w[held] = w3.predict_weights(m, cov[held], base[held])
    return w


def spread_to_tambons(wc, unit_of_cell, tam_of_cell, totals, obs_index, keep_cell):
    wc = np.where(keep_cell, wc, 0)
    wsum = pd.Series(wc).groupby(unit_of_cell).sum()
    share = wc / wsum.reindex(unit_of_cell).to_numpy()
    val = np.nan_to_num(share * totals.reindex(unit_of_cell).to_numpy())
    return pd.Series(val).groupby(tam_of_cell).sum().reindex(obs_index).fillna(0)


def rescale(tam_values, unit_key, totals):
    s = tam_values.groupby(unit_key).transform("sum")
    return tam_values / s.replace(0, np.nan) * totals.reindex(unit_key).to_numpy()


def main():
    with rasterio.open(GRID_TIF) as src:
        T, shape = src.transform, (src.height, src.width)
    with rasterio.open(INTERIM / "tambon_idx.tif") as src:
        tidx_flat = src.read(1).ravel()
    tambons = pd.read_parquet(INTERIM / "tambons.parquet")
    by_idx = tambons.set_index("idx")
    settled = pd.read_parquet(INTERIM / "settled.parquet")
    cov = pd.read_parquet(INTERIM / "covariates.parquet")
    cov = cov.fillna(cov.median())
    dopa_all = pd.read_parquet(INTERIM / "dopa_tambon.parquet")
    tam_of_cell = by_idx.tambon.reindex(settled.idx.to_numpy()).to_numpy()
    dist_of_cell = pd.Series(tam_of_cell).str[:4].to_numpy()
    prov_of_cell = pd.Series(tam_of_cell).str[:2].to_numpy()
    area = w3.cell_area(settled, tambons)
    base = w3.base_measure(cov, area, "per_building")
    bcount = cov.bcount.to_numpy()
    out, tables = {}, []

    def wp_tambons(path):
        c, val = v.worldpop_on_grid(shape, T, path)
        return pd.Series(val).groupby(by_idx.tambon.reindex(tidx_flat[c]).fillna("outside").to_numpy()).sum()

    for year, wp_path, tests in [(EARLY, v.WORLDPOP_2020, ["province", "bangkok"]),
                                 (2024, WORLDPOP_R2025A[2025], ["district"])]:
        dopa = dopa_all[dopa_all.year == year]
        bad = set(dopa.loc[~dopa.in_polygons & (dopa["pop"] > 0), "tambon"].str[:4])
        obs = dopa[dopa.in_polygons & ~dopa.tambon.str[:4].isin(bad)].set_index("tambon")["pop"]
        keep = pd.Series(tam_of_cell).isin(obs.index).to_numpy()
        w_rf = cv_weights(w3.load_covariates(settled, year), settled, tambons, dopa[dopa.in_polygons],
                          base, area, prov_of_cell, bad)
        wp_tam = wp_tambons(wp_path).reindex(obs.index).fillna(0)
        for test in tests:
            if test == "province":
                key_cell, key_obs, label = prov_of_cell, obs.index.str[:2], f"V3b_province_to_tambon_{year}"
                sel = np.ones(len(obs), bool)
            elif test == "bangkok":
                key_cell, key_obs, label = prov_of_cell, obs.index.str[:2], f"V3c_bangkok_city_to_khwaeng_{year}"
                sel = obs.index.str[:2] == BANGKOK
            else:
                key_cell, key_obs, label = dist_of_cell, obs.index.str[:4], f"V3d_district_to_tambon_{year}"
                sel = np.ones(len(obs), bool)
            totals = obs.groupby(key_obs).sum()
            methods = {
                "rf_per_building_province_cv": spread_to_tambons(w_rf, key_cell, tam_of_cell, totals, obs.index, keep),
                "building_count": spread_to_tambons(bcount, key_cell, tam_of_cell, totals, obs.index, keep),
                f"worldpop_{'2020' if year == EARLY else 'r2025a_2025'}": rescale(wp_tam, key_obs, totals),
            }
            out[label] = {k: v.errors(np.nan_to_num(m.to_numpy()[sel]), obs.to_numpy()[sel]) for k, m in methods.items()}
            tables.append(pd.DataFrame({"test": label, "tambon": obs.index[sel], "dopa": obs.to_numpy()[sel],
                                        **{k: np.nan_to_num(m.to_numpy()[sel]) for k, m in methods.items()}}))
    (OUT / "validation" / "holdout_extra.json").write_text(json.dumps(out, indent=1))
    pd.concat(tables, ignore_index=True).to_csv(OUT / "validation" / "holdout_extra_tambon.csv", index=False)
    for k, d in out.items():
        print(k)
        print(pd.DataFrame(d).T[["median_APE", "pct_RMSE", "R2", "D"]].to_string())


if __name__ == "__main__":
    main()
