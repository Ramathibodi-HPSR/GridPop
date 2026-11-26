"""Step 12: does the number of houses per tambon place people better? 26 Nov 2026.

Percy asked (25 Nov 2026) to add the number of houses per tambon as a
covariate. Source: DOPA's year-end counts, column จำนวนบ้าน (หลังคาเรือน), in
HRH's data/pop/grand/pop_<year>.xlsx for the years of config.YEARS (December
2562 and 2567 since 26 Nov 2026; 2563 and 2567 in the first run). Tambon rows only (province, registry-office and national rows have 0 in
the lower codes), summed by tambon code, since a tambon split between a
district and a municipal registry office appears once per office.

Covariates, the same value for every settled cell of the area (like the
Degree of Urbanisation shares):
  houses_per_b           tambon houses / Google buildings in the tambon
  houses_per_b_district  the same at district level

Each set is added to the production forest (the 18 covariates of step 3) and
tested as step 10 tests night-time lights: district -> tambon,
province -> tambon and Bangkok -> khwaeng, both years, forests fitted with
whole provinces held out, N_SEEDS seeds with the same folds, the district test
broken down by footprint-density quintile.

Leakage. The houses come from the same table of the house register as the
tambon counts that the hold-out test scores against (checked below: the
workbooks' tambon populations equal dopa_tambon.parquet, tambon for tambon). A
tambon's houses predict its registered people almost by construction (median
about 2.7-2.9 registered people per house), so a gain in the hold-out test
shows that the grid reproduces the register more closely, not that it places
residents better. What the hold-out can and cannot judge:
  houses_per_b           cannot be judged by any of the three tests
  houses_per_b_district  can be judged by the district -> tambon test only:
                         it is the same within a district, so it carries no
                         tambon count into the district test (it still carries
                         district counts into the province and Bangkok tests)
Fair test, run here: a national total spread to provinces by each set's
production forest (all tambons, as in step 3; N_SEEDS seeds), scored against
the 2025 census, which counts residents whether or not they are registered,
beside the house register's own province shares and the houses alone. It
judges placement between provinces only; production fixes province totals
from the registry, so it shows whether houses pull the grid toward the
register or toward residents, not the within-province gain. A within-province
test needs census counts by district (limitation 8 of draft 3).

Not adopted into the production model: Percy decides.

Output: output/validation/households_test.json
"""
import importlib
import json
import time

import numpy as np
import pandas as pd

from config import BANGKOK, CENSUS_2025, HOUSES, INTERIM, OUT, SEED, YEARS

w3 = importlib.import_module("03_weights")
v = importlib.import_module("05_validate")
h = importlib.import_module("09_holdout_extra")
t10 = importlib.import_module("10_covariate_test")

SETS = {"base": [], "houses_tambon": ["houses_per_b"], "houses_district": ["houses_per_b_district"]}
N_SEEDS = 5
TESTS = t10.TESTS
OUTFILE = OUT / "validation" / "households_test.json"
JUDGEABLE = {"houses_tambon": [], "houses_district": ["district_to_tambon"]}


def read_houses(path):
    d = pd.read_excel(path, dtype=str)
    d.columns = ["ym", "prov_id", "prov", "office_id", "office", "tam_id", "tam",
                 "vil_id", "vil", "male", "female", "total", "hh"]
    for c in ["total", "hh"]:
        d[c] = pd.to_numeric(d[c].str.replace(",", ""))
    t = d[d.tam_id != "0"].groupby("tam_id")[["total", "hh"]].sum()
    assert t.hh.sum() == d.loc[d.prov_id == "0", "hh"].iloc[0], "tambon rows do not add up to the national houses"
    return t


def main():
    t_start = time.time()
    tambons = pd.read_parquet(INTERIM / "tambons.parquet")
    by_idx = tambons.set_index("idx")
    settled = pd.read_parquet(INTERIM / "settled.parquet")
    cov0 = pd.read_parquet(INTERIM / "covariates.parquet")
    dopa_all = pd.read_parquet(INTERIM / "dopa_tambon.parquet")
    tam_of_cell = by_idx.tambon.reindex(settled.idx.to_numpy()).to_numpy()
    dist_of_cell = pd.Series(tam_of_cell).str[:4].to_numpy()
    prov_of_cell = pd.Series(tam_of_cell).str[:2].to_numpy()
    area = w3.cell_area(settled, tambons)
    base = cov0.bcount.to_numpy()
    dens = (pd.Series(cov0.barea.to_numpy()).groupby(tam_of_cell).sum() / by_idx.set_index("tambon").area_km2)
    b_tam = pd.Series(base).groupby(tam_of_cell).sum()
    b_dist = pd.Series(base).groupby(dist_of_cell).sum()
    census = pd.read_csv(CENSUS_2025, dtype={"province": str}).set_index("province")["pop"]
    out = {"sets": SETS, "n_seeds": N_SEEDS, "seeds": [SEED + k for k in range(N_SEEDS)],
           "judgeable_by_holdout": JUDGEABLE, "files": {}}

    for year in YEARS:
        hh = read_houses(HOUSES[year])
        dopa = dopa_all[dopa_all.year == year]
        same = dopa.set_index("tambon")["pop"].reindex(hh.index)
        out["files"][year] = {
            "file": HOUSES[year].name, "tambon_codes": int(len(hh)), "houses": int(hh.hh.sum()),
            "registered": int(hh.total.sum()),
            "tambon_pop_equals_dopa_tambon": bool((same == hh.total).all()),
            "people_per_house_p10_p50_p90": [round(float(x), 2) for x in (hh.total / hh.hh).quantile([.1, .5, .9])],
            "houses_in_polygon_tambons_pct": round(float(100 * hh.hh[hh.index.isin(tambons.tambon)].sum() / hh.hh.sum()), 3)}
        hpb = (hh.hh.reindex(b_tam.index) / b_tam).astype("float32")
        hpb_d = (hh.hh.groupby(hh.index.str[:4]).sum().reindex(b_dist.index) / b_dist).astype("float32")
        extra = {"houses_per_b": hpb.reindex(tam_of_cell).to_numpy(),
                 "houses_per_b_district": hpb_d.reindex(dist_of_cell).to_numpy()}
        out["files"][year]["settled_cells_missing"] = {k: round(float(np.isnan(x).mean()), 5) for k, x in extra.items()}

        bad = set(dopa.loc[~dopa.in_polygons & (dopa["pop"] > 0), "tambon"].str[:4])
        obs = dopa[dopa.in_polygons & ~dopa.tambon.str[:4].isin(bad)].set_index("tambon")["pop"]
        keep = pd.Series(tam_of_cell).isin(obs.index).to_numpy()
        quint = pd.qcut(dens.reindex(obs.index), 5, labels=["q1_sparse", "q2", "q3", "q4", "q5_dense"]).to_numpy()
        cov = w3.load_covariates(settled, year)
        tests = [("district_to_tambon", dist_of_cell, obs.index.str[:4], np.ones(len(obs), bool)),
                 ("province_to_tambon", prov_of_cell, obs.index.str[:2], np.ones(len(obs), bool)),
                 ("bangkok_city_to_khwaeng", prov_of_cell, obs.index.str[:2], obs.index.str[:2] == BANGKOK)]
        for name, cols in SETS.items():
            c = cov.assign(**{k: extra[k] for k in cols})
            c = c.fillna(c.median())
            for k in range(N_SEEDS):
                seed = SEED + k
                t0 = time.time()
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
                    Xt, yt = w3.training_table(c, settled, tambons, dopa[dopa.in_polygons], target="per_building")
                    Xt = Xt[~Xt.index.str[:4].isin(bad)]
                    m = w3.fit(Xt, yt.reindex(Xt.index), seed=seed)
                    imp = dict(zip(Xt.columns, m.feature_importances_.round(4)))
                    out.setdefault(f"importance_{year}", {})[name] = {
                        "oob_r2": round(m.oob_score_, 4), **{kk: float(imp[kk]) for kk in cols},
                        "rank": {kk: int(sorted(imp, key=lambda z: -imp[z]).index(kk)) + 1 for kk in cols}}
                print(f"{year} {name:16s} seed {seed} " + " ".join(
                    f"{t.split('_')[0]} {out[f'{t}_{year}'][name][str(seed)]['median_APE']:.2f}" for t in TESTS)
                    + f" ({time.time() - t0:.0f} s)", flush=True)
                OUTFILE.write_text(json.dumps(out, indent=1, default=float))

            # Fair test (2024 only): national total to provinces against the 2025 census
            if year == 2024:
                Xt, yt = w3.training_table(c, settled, tambons, dopa[dopa.in_polygons], target="per_building")
                Xt = Xt[~Xt.index.str[:4].isin(bad)]
                for k in range(N_SEEDS):
                    m = w3.fit(Xt, yt.reindex(Xt.index), seed=SEED + k)
                    wp = pd.Series(w3.predict_weights(m, c, base)).groupby(prov_of_cell).sum().reindex(census.index)
                    pred = wp / wp.sum() * census.sum()
                    out.setdefault("census_national_to_province_2024", {}).setdefault(name, {})[str(SEED + k)] = \
                        v.errors(pred.to_numpy(), census.to_numpy())
                print(f"census test {name}: D " + " ".join(f"{r['D']:.4f}" for r in out["census_national_to_province_2024"][name].values()), flush=True)
                OUTFILE.write_text(json.dumps(out, indent=1, default=float))

    # References for the census test: register shares, houses and buildings alone
    hh24 = read_houses(HOUSES[2024])
    dopa24 = dopa_all[dopa_all.year == 2024]
    refs = {"house_register_pop": dopa24.groupby(dopa24.tambon.str[:2])["pop"].sum(),
            "houses_alone": hh24.hh.groupby(hh24.index.str[:2]).sum(),
            "building_count_alone": pd.Series(base).groupby(prov_of_cell).sum()}
    out["census_references_2024"] = {}
    for k, s in refs.items():
        s = s.reindex(census.index).fillna(0)
        out["census_references_2024"][k] = v.errors((s / s.sum() * census.sum()).to_numpy(), census.to_numpy())
    cen = out["census_national_to_province_2024"]
    out["census_summary_2024"] = {n: {sc: round(float(np.mean([r[sc] for r in d.values()])), 4) for sc in ("MAPE", "median_APE", "pct_RMSE", "D")}
                                  for n, d in cen.items()}
    out["summary"] = summarise(out)
    out["minutes"] = round((time.time() - t_start) / 60, 1)
    OUTFILE.write_text(json.dumps(out, indent=1, default=float))
    for key, sets in out["summary"].items():
        print(key)
        print(pd.DataFrame({n: {f"{sc}_{s}": d[sc][s] for sc in ("median_APE", "pct_RMSE") for s in ("mean", "sd", "change_from_base")}
                            for n, d in sets.items()}).T.to_string())
    print(json.dumps(out["census_summary_2024"], indent=1))
    print(json.dumps(out["census_references_2024"], indent=1))


def summarise(out):
    """Step 10's summary (mean, sd, min, max over seeds; change of the mean from
    the base set's mean), plus the same for the district test's density quintiles."""
    summ = t10.summarise(out)
    for year in YEARS:
        key = f"district_to_tambon_{year}"
        base = out[key]["base"]
        for name, by_seed in out[key].items():
            q = pd.DataFrame([r["median_APE_by_density"] for r in by_seed.values()]).mean()
            qb = pd.DataFrame([r["median_APE_by_density"] for r in base.values()]).mean()
            summ[key][name]["median_APE_by_density_mean"] = q.round(3).to_dict()
            summ[key][name]["median_APE_by_density_change_from_base"] = (q - qb).round(3).to_dict()
    return summ


if __name__ == "__main__":
    main()
