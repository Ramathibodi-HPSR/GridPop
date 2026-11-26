"""Step 5: how the registry grid compares with DOPA, WorldPop and the census.

V1  province totals: NHSO grid, DOPA and WorldPop against the 2025 census
    (1 April 2025; there was no 2020 census), for the December 2024 registries
    and WorldPop R2025A for 2025, when those files are present
V2  unit-anchored registrants (UC + STP) per control zone against DOPA
V3  hold-out test of the disaggregation: district totals spread to tambons,
    compared with DOPA tambon counts, for several weightings (the early year,
    December 2019 since 26 Nov 2026; WorldPop's 2020 layers stand in for 2019)
V4  dissimilarity between the three populations at province, district,
    tambon and 1 km level

Outputs: output/validation/*.csv and output/validation/summary.json
"""
import json

import numpy as np
import pandas as pd
import rasterio
from sklearn.model_selection import GroupKFold

from config import BANGKOK, CENSUS_2025, EARLY, GRID_TIF, INTERIM, OUT, SEED, WORLDPOP_2020, WORLDPOP_R2025A, YEARS
import importlib

w3 = importlib.import_module("03_weights")
VAL = OUT / "validation"
BLOCK = 10  # 10 x 10 cells of 3" = 30" (~0.9 km)


def worldpop_on_grid(shape, T, path=WORLDPOP_2020):
    """WorldPop counts summed onto this grid's cells (by cell centre)."""
    with rasterio.open(path) as src:
        a = src.read(1)
        wt = src.transform
        nod = src.nodata
    r, c = np.nonzero((a > 0) & (a != nod))
    v = a[r, c].astype("float64")
    lon = wt.c + (c + 0.5) * wt.a
    lat = wt.f + (r + 0.5) * wt.e
    gr = np.floor((lat - T.f) / T.e + 1e-6).astype(np.int64)
    gc = np.floor((lon - T.c) / T.a + 1e-6).astype(np.int64)
    ok = (gr >= 0) & (gr < shape[0]) & (gc >= 0) & (gc < shape[1])
    return gr[ok] * shape[1] + gc[ok], v[ok]


def dissimilarity(a, b):
    """Index of dissimilarity: share of people who would have to move for the
    two distributions to match (both normalised to 1)."""
    a = np.asarray(a, float)
    b = np.asarray(b, float)
    return 0.5 * np.abs(a / a.sum() - b / b.sum()).sum()


def errors(pred, obs):
    e = pred - obs
    return {
        "n": int(len(obs)),
        "MAE": round(float(np.abs(e).mean()), 1),
        "MAPE": round(float(100 * np.mean(np.abs(e) / np.maximum(obs, 1))), 2),
        "RMSE": round(float(np.sqrt((e ** 2).mean())), 1),
        "pct_RMSE": round(float(100 * np.sqrt((e ** 2).mean()) / obs.mean()), 2),
        "median_APE": round(float(100 * np.median(np.abs(e) / np.maximum(obs, 1))), 2),
        "share_APE_over_25": round(float(100 * np.mean(np.abs(e) / np.maximum(obs, 1) > 0.25)), 2),
        "R2": round(float(1 - (e ** 2).sum() / ((obs - obs.mean()) ** 2).sum()), 4),
        "D": round(float(dissimilarity(pred, obs)), 4),
    }


def main():
    VAL.mkdir(parents=True, exist_ok=True)
    with rasterio.open(GRID_TIF) as src:
        T, shape = src.transform, (src.height, src.width)
    with rasterio.open(INTERIM / "tambon_idx.tif") as src:
        tidx_flat = src.read(1).ravel()
    tambons = pd.read_parquet(INTERIM / "tambons.parquet")
    by_idx = tambons.set_index("idx")
    settled = pd.read_parquet(INTERIM / "settled.parquet")
    cov = w3.load_covariates(settled, EARLY)  # the hold-out test (V3) uses the early year's counts
    dopa_all = pd.read_parquet(INTERIM / "dopa_tambon.parquet")
    zones_all = pd.read_parquet(INTERIM / "zones.parquet")
    units_all = pd.read_parquet(INTERIM / "nhso_units.parquet")
    cells = settled.cell.to_numpy()
    tam_of_cell = by_idx.tambon.reindex(settled.idx.to_numpy()).to_numpy()
    area = w3.cell_area(settled, tambons)
    summary = {}

    # WorldPop by tambon and on the grid: 2020 (the file PC-Map uses) for the
    # early registries (December 2019 since 26 Nov 2026), R2025A 2025 (1 January
    # 2025) for the December 2024 ones
    wp_files = {EARLY: WORLDPOP_2020, 2024: WORLDPOP_R2025A[2025]}
    wp = {}
    for year, path in wp_files.items():
        if not path.exists():
            continue
        cell_, val_ = worldpop_on_grid(shape, T, path)
        tam_ = pd.Series(val_).groupby(by_idx.tambon.reindex(tidx_flat[cell_]).fillna("outside").to_numpy()).sum()
        summary[f"worldpop_{path.stem}_total"] = round(float(val_.sum()))
        summary[f"worldpop_{path.stem}_outside_tambons"] = round(float(tam_.get("outside", 0)))
        wp[year] = (cell_, val_, tam_.drop("outside", errors="ignore"))
    wp_cell, wp_val, wp_tam = wp[EARLY]

    for year in YEARS:
        a = pd.read_parquet(INTERIM / f"alloc_{year}.parquet")
        a["nhso"] = a.uc + a.stp + a.other
        t = a.groupby(tam_of_cell)[["nhso", "uc", "stp", "other", "dopa"]].sum()
        t.index.name = "tambon"
        if year in wp:
            t["worldpop"] = wp[year][2].reindex(t.index).fillna(0)
        t.to_csv(VAL / f"tambon_{year}.csv")
        levels = {"province": t.index.str[:2], "district": t.index.str[:4], "tambon": t.index}

        # V1 province totals
        p = t.groupby(levels["province"]).sum()
        if year == 2024 and CENSUS_2025.exists():
            census = pd.read_csv(CENSUS_2025, dtype={"province": str}).set_index("province")["pop"]
            p["census"] = census.reindex(p.index)
        p.to_csv(VAL / f"province_{year}.csv")
        if "census" in p:
            v1 = {}
            for src in [c for c in ["nhso", "dopa", "worldpop"] if c in p]:
                v1[src] = errors(p[src].to_numpy(), p.census.to_numpy())
                v1[src + "_shares"] = errors((p[src] / p[src].sum() * p.census.sum()).to_numpy(), p.census.to_numpy())
            summary[f"V1_{year}"] = v1

        # V4 dissimilarity at each level (and 1 km against WorldPop)
        pairs = [("nhso", "dopa")] + ([("nhso", "worldpop"), ("dopa", "worldpop")] if year in wp else [])
        if "census" in p:
            pairs += [(x, "census") for x in ["nhso", "dopa", "worldpop"] if x in p]
        v4 = {}
        for name, key in levels.items():
            g = p if name == "province" else t.groupby(key).sum()
            v4[name] = {f"{x}_vs_{y}": round(float(dissimilarity(g[x], g[y])), 4) for x, y in pairs
                        if y in g and x in g}
        blk = (cells // shape[1] // BLOCK) * (shape[1] // BLOCK + 1) + (cells % shape[1]) // BLOCK
        b = a.groupby(blk)[["nhso", "dopa"]].sum()
        if year in wp:
            wc, wv = wp[year][0], wp[year][1]
            wb = (wc // shape[1] // BLOCK) * (shape[1] // BLOCK + 1) + (wc % shape[1]) // BLOCK
            b = b.join(pd.Series(wv).groupby(wb).sum().rename("worldpop"), how="outer").fillna(0)
        grid_pairs = [(x, y) for x, y in pairs if y != "census"]
        v4["1km"] = {f"{x}_vs_{y}": round(float(dissimilarity(b[x], b[y])), 4) for x, y in grid_pairs}
        v4["1km_log_corr"] = {f"{x}_vs_{y}": round(float(np.corrcoef(np.log1p(b[x]), np.log1p(b[y]))[0, 1]), 4)
                              for x, y in grid_pairs}
        summary[f"V4_{year}"] = v4

        # V2 unit-anchored registrants per zone against DOPA in the zone
        zones = zones_all[zones_all.year == year].set_index("district").zone
        tz = t.groupby(zones.reindex(t.index.str[:4]).to_numpy())[["uc", "stp", "nhso", "dopa"]].sum()
        tz["ratio_unit_to_dopa"] = (tz.uc + tz.stp) / tz.dopa
        prov_ratio = tz.groupby(tz.index.str[:2]).apply(lambda g: (g.uc.sum() + g.stp.sum()) / g.dopa.sum())
        tz["ratio_vs_province"] = tz.ratio_unit_to_dopa / prov_ratio.reindex(tz.index.str[:2]).to_numpy()
        tz.to_csv(VAL / f"zones_{year}.csv")
        r = tz.ratio_vs_province
        summary[f"V2_{year}"] = {
            "zones": int(len(tz)),
            "national_ratio": round(float((tz.uc.sum() + tz.stp.sum()) / tz.dopa.sum()), 4),
            "zone_ratio_p10_p50_p90": [round(float(q), 3) for q in tz.ratio_unit_to_dopa.quantile([.1, .5, .9])],
            "share_zones_more_than_10pct_off_province": round(float(100 * np.mean(np.abs(r - 1) > 0.10)), 2),
            "dopa_pop_in_those_zones_pct": round(float(100 * tz.dopa[np.abs(r - 1) > 0.10].sum() / tz.dopa.sum()), 2),
        }

    # V3 hold-out: spread the early year's DOPA district totals to tambons
    dopa = dopa_all[dopa_all.year == EARLY]
    bad = set(dopa.loc[~dopa.in_polygons & (dopa["pop"] > 0), "tambon"].str[:4])
    obs = dopa[dopa.in_polygons & ~dopa.tambon.str[:4].isin(bad)].set_index("tambon")["pop"]
    dist_tot = obs.groupby(obs.index.str[:4]).sum()
    keep_cell = pd.Series(tam_of_cell).isin(obs.index).to_numpy()
    dist_of_cell = pd.Series(tam_of_cell).str[:4].to_numpy()

    def tambon_from_weights(wc):
        wc = np.where(keep_cell, wc, 0)
        wsum = pd.Series(wc).groupby(dist_of_cell).sum()
        share = wc / wsum.reindex(dist_of_cell).to_numpy()
        val = np.nan_to_num(share * dist_tot.reindex(dist_of_cell).to_numpy())
        return pd.Series(val).groupby(tam_of_cell).sum().reindex(obs.index).fillna(0)

    tamtab = tambons.set_index("tambon")
    methods = {}
    # total area, ignoring buildings (simple areal weighting)
    ar = tamtab.area_km2.reindex(obs.index)
    methods["areal"] = ar / ar.groupby(ar.index.str[:4]).transform("sum") * dist_tot.reindex(obs.index.str[:4]).to_numpy()
    methods["settled_area"] = tambon_from_weights(area)
    methods["building_count"] = tambon_from_weights(cov.bcount.to_numpy())
    methods["building_area"] = tambon_from_weights(cov.barea.to_numpy())
    # Random forests: trained at district level (no tambon counts seen), and
    # the production set-up (tambon-trained) with whole provinces held out,
    # for each target (rate per settled km2, per building, per m2 of building)
    prov_of_cell = pd.Series(tam_of_cell).str[:2].to_numpy()
    dsub = dopa[dopa.in_polygons]
    for target in ["density", "per_building", "per_area"]:
        base = w3.base_measure(cov, area, target)
        Xd, yd = w3.training_table(cov, settled, tambons, dsub, level="district", target=target)
        Xd = Xd[~Xd.index.isin(bad)]
        rf = w3.fit(Xd, yd.reindex(Xd.index))
        methods[f"rf_{target}_district_trained"] = tambon_from_weights(w3.predict_weights(rf, cov, base))
        Xt, yt = w3.training_table(cov, settled, tambons, dsub, target=target)
        Xt = Xt[~Xt.index.str[:4].isin(bad)]
        yt = yt.reindex(Xt.index)
        wcv = np.zeros(len(cov), "float32")
        for tr, te in GroupKFold(n_splits=5).split(Xt, yt, Xt.index.str[:2]):
            m = w3.fit(Xt.iloc[tr], yt.iloc[tr], seed=SEED)
            held = np.isin(prov_of_cell, Xt.index[te].str[:2].unique())
            wcv[held] = w3.predict_weights(m, cov[held], base[held])
        methods[f"rf_{target}_province_cv"] = tambon_from_weights(wcv)
    # WorldPop 2020, rescaled to DOPA district totals
    wt = wp_tam.reindex(obs.index).fillna(0)
    wsum = wt.groupby(wt.index.str[:4]).transform("sum")
    methods["worldpop_2020"] = wt / wsum.replace(0, np.nan) * dist_tot.reindex(obs.index.str[:4]).to_numpy()

    if WORLDPOP_R2025A[2020].exists():
        c2, v2_ = worldpop_on_grid(shape, T, WORLDPOP_R2025A[2020])
        wt2 = pd.Series(v2_).groupby(by_idx.tambon.reindex(tidx_flat[c2]).fillna("outside").to_numpy()).sum()
        wt2 = wt2.reindex(obs.index).fillna(0)
        ws2 = wt2.groupby(wt2.index.str[:4]).transform("sum")
        methods["worldpop_r2025a_2020"] = wt2 / ws2.replace(0, np.nan) * dist_tot.reindex(obs.index.str[:4]).to_numpy()
    v3 = {k: errors(np.nan_to_num(v.to_numpy()), obs.to_numpy()) for k, v in methods.items()}
    bkk = obs.index.str[:2] == BANGKOK
    v3_bkk = {k: errors(np.nan_to_num(v.to_numpy()[bkk]), obs.to_numpy()[bkk]) for k, v in methods.items()}
    pd.DataFrame({k: v for k, v in methods.items()} | {"dopa": obs}).to_csv(VAL / f"v3_tambon_{EARLY}.csv")
    summary[f"V3_{EARLY}"] = v3
    summary[f"V3_{EARLY}_bangkok"] = v3_bkk
    (VAL / "summary.json").write_text(json.dumps(summary, indent=1))
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
