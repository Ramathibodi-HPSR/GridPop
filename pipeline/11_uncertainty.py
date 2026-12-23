"""Step 11: uncertainty intervals (Percy, 25 Nov 2026; limitation 8 of draft 3).

(a) Prediction intervals for tambon counts in the hold-out tests

The tests are those of steps 5 and 9: district totals and province totals
spread to tambons, with the early (2019) and the 2024 house register, by forests that
never saw the province they predict (GroupKFold over provinces, 5 folds,
people per building, the production covariates, seed SEED). GroupKFold does not
shuffle, so the folds, the forests and the point predictions are those of
step 9 (checked: the median errors below reproduce Table 3).

The conformity score of tambon i is its absolute log error,
  R_i = |log(1 + y_i) - log(1 + yhat_i)|,
so intervals are multiplicative: a tambon of 500 people and one of 20,000 get
the same relative width. Two ways of building intervals are evaluated, each
time on provinces that neither the forest nor the calibration residuals came
from:

  split  Split conformal (Lei et al. 2018) with the other four folds as the
         calibration set: for a tambon in fold k, the interval is
         yhat_i x/÷ exp(q_k), where q_k is the ceil((1 - alpha)(n + 1))-th
         smallest out-of-fold score among the n tambons of the other folds.
         Those scores come from forests that saw fold k, so the scores are
         close to, but not exactly, exchangeable with fold k's; the guarantee
         of 1 - alpha is approximate. Also given within footprint-density
         quintiles (calibration on the same quintile only, a "Mondrian"
         version), because errors differ by density.
  cv+    CV+ (Barber et al. 2021) evaluated by nested cross-validation. For
         outer fold k, the four other folds are the training set and their
         own folds the inner folds: ten extra forests per year, one for each
         pair of folds left out, fitted on three-fifths of the provinces. For
         a tambon i in fold k and each training tambon j in inner fold k',
         mu_j(i) is the prediction for i by the forest that left out k and k',
         and the interval is [the floor(alpha(n + 1))-th smallest of
         mu_j(i) - R_j, the ceil((1 - alpha)(n + 1))-th smallest of
         mu_j(i) + R_j], over the n training tambons. Barber et al. prove
         coverage of at least 1 - 2 alpha (less a small term in K and n) for
         exchangeable data, and report about 1 - alpha in practice. Its
         forests see fewer provinces than production, so it is the
         conservative of the two.

Coverage is the share of held-out tambons whose house-register count lies in
its interval, for nominal 50% and 90% intervals: overall, Bangkok (khwaeng),
by quintile of footprint density (m2 of buildings per km2 of tambon, as in
step 10) and by fold; and the spread of coverage across provinces. Tambons are
not exchangeable across provinces (errors cluster by province), so coverage
is an empirical result here, not a guarantee. "production" gives the
quantiles of all out-of-fold scores: the width a tambon of the grid would get.

(b) 95% intervals for the share within 2 km of a class P unit (Table 5)

Two sources of error are propagated to the national share for the layers this
pipeline builds (registry, all rights and UCS, December 2024; census-adjusted,
2025). The WorldPop layers and building counts at census totals involve no
forest, so they get no interval here, and the province-total part of the gap
split is fixed.

  1. The forest's own randomness: the production forest (all 7,424 tambons,
     500 trees) refitted under N_SEEDS seeds (SEED, SEED+1, ...; the first
     reproduces weights_2024.npy).
  2. Placement error between tambons: for each seed, N_DRAWS draws in which
     every tambon's weights are multiplied by exp(e_t), with e_t drawn with
     replacement from the signed out-of-fold log errors of the 2024
     district -> tambon test in (a), log((1 + y)/(1 + yhat)). Totals are
     then spread again within each control unit (zone or province) and the
     census factors applied, so every control total and province total is
     kept, and only the split between tambons moves, by errors of the size
     the hold-out test found. Placement within tambons is not perturbed
     (no count exists to test it; limitation 3).

The interval is the 2.5th to 97.5th percentile of the N_SEEDS x N_DRAWS shares.
Two sensitivity pools: errors from the province -> tambon test (larger; the
step that places other rights and all of Bangkok), and the district errors
drawn within the tambon's density quintile (keeps any link between density,
which goes with nearness to units, and the direction of error). Draws are
independent between tambons: errors that run together across a district or
province would widen the interval, so it is a lower bound on placement
uncertainty, and it says nothing about the house register being the training
truth (limitation 1) or about the census itself (limitation 2).

References (checked from memory, 26 Nov 2026; ❓ marks what to verify):
  Lei, Jing, Max G'Sell, Alessandro Rinaldo, Ryan J. Tibshirani, and Larry
    Wasserman. 2018. "Distribution-Free Predictive Inference for Regression."
    Journal of the American Statistical Association 113 (523): 1094-1111.
    https://doi.org/10.1080/01621459.2017.1307116 (❓ DOI and pages)
  Barber, Rina Foygel, Emmanuel J. Candes, Aaditya Ramdas, and Ryan J.
    Tibshirani. 2021. "Predictive Inference with the Jackknife+." Annals of
    Statistics 49 (1): 486-507. https://doi.org/10.1214/20-AOS1965
    (❓ DOI; the CV+ bound is their Theorem 4 ❓ number)

Usage: ../.venv/bin/python 11_uncertainty.py
Output: output/validation/uncertainty.json
"""
import importlib
import json
import time

import numpy as np
import pandas as pd
import rasterio
from scipy.spatial import cKDTree
from sklearn.model_selection import GroupKFold

from config import BANGKOK, CENSUS_2025, FACILITIES, GRID_TIF, INTERIM, OUT, SEED, YEARS

import placement

w3 = importlib.import_module("03_weights")
v = importlib.import_module("05_validate")
a6 = importlib.import_module("06_access")
h = importlib.import_module("09_holdout_extra")

N_FOLDS = 5
NOMINAL = (0.5, 0.9)
N_SEEDS = 10
N_DRAWS = 200
KM = 2
OUTFILE = OUT / "validation" / "uncertainty.json"
QUINTS = ["q1_sparse", "q2", "q3", "q4", "q5_dense"]


def log(msg, t0=[time.time()]):
    print(f"[{time.time() - t0[0]:6.0f} s] {msg}", flush=True)


def rd(x, k=4):
    return None if x is None or not np.isfinite(x) else round(float(x), k)


def kth(a, k, axis=None):
    """k-th smallest (1-based) along axis; -inf below 1, +inf above n."""
    n = a.shape[-1] if axis is not None else a.size
    if k < 1:
        return np.full(a.shape[0], -np.inf) if axis is not None else -np.inf
    if k > n:
        return np.full(a.shape[0], np.inf) if axis is not None else np.inf
    if axis is None:
        return np.partition(a, k - 1)[k - 1]
    return np.partition(a, k - 1, axis=axis)[:, k - 1]


def coverage_table(covered, width, obs_index, quint, fold):
    """Coverage overall, Bangkok, by density quintile, by fold, across provinces;
    width as the median multiplicative half-width (exp of half the log width)."""
    s = pd.Series(covered, index=obs_index)
    prov = pd.Series(obs_index.str[:2], index=obs_index)
    by_prov = s.groupby(prov).mean()
    bkk = obs_index.str[:2] == BANGKOK
    return {
        "coverage": rd(s.mean()), "coverage_bangkok": rd(s[bkk].mean()), "n_bangkok": int(bkk.sum()),
        "coverage_by_density": {q: rd(s[quint == q].mean()) for q in QUINTS},
        "coverage_by_fold": {str(k): rd(s[fold == k].mean()) for k in range(N_FOLDS)},
        "coverage_across_provinces_p10_p50_p90": [rd(x) for x in by_prov.quantile([.1, .5, .9])],
        "provinces": int(len(by_prov)),
        "median_halfwidth_factor": rd(np.exp(np.median(width) / 2)),
        "median_halfwidth_factor_bangkok": rd(np.exp(np.median(width[bkk]) / 2)),
    }


def part_a(year, cov_base, settled, tambons, dopa_all, keys, dens):
    """Hold-out intervals for one year. Returns results and the out-of-fold
    signed log errors of each test (for part b)."""
    tam_of_cell, dist_of_cell, prov_of_cell = keys
    dopa = dopa_all[dopa_all.year == year]
    bad = set(dopa.loc[~dopa.in_polygons & (dopa["pop"] > 0), "tambon"].str[:4])
    obs = dopa[dopa.in_polygons & ~dopa.tambon.str[:4].isin(bad)].set_index("tambon")["pop"]
    keep = pd.Series(tam_of_cell).isin(obs.index).to_numpy()
    cov = w3.load_covariates(settled, year)
    base = cov_base.bcount.to_numpy()  # people per building: the weight is rate x building count
    Xt, yt = w3.training_table(cov, settled, tambons, dopa[dopa.in_polygons], target="per_building")
    Xt = Xt[~Xt.index.str[:4].isin(bad)]
    yt = yt.reindex(Xt.index)
    folds = list(GroupKFold(n_splits=N_FOLDS).split(Xt, yt, Xt.index.str[:2]))
    prov_fold = {p: k for k, (_, te) in enumerate(folds) for p in Xt.index[te].str[:2].unique()}
    tam_fold = np.array([prov_fold[p] for p in Xt.index.str[:2]])
    cell_fold = pd.Series(prov_of_cell).map(prov_fold).fillna(-1).astype(int).to_numpy()
    obs_fold = pd.Series(obs.index.str[:2]).map(prov_fold).to_numpy()
    assert not np.isnan(obs_fold.astype(float)).any()
    quint = pd.qcut(dens.reindex(obs.index), 5, labels=QUINTS).to_numpy()

    def fit_predict(left_out):
        tr = ~np.isin(tam_fold, left_out)
        m = w3.fit(Xt[tr], yt[tr], seed=SEED)
        held = np.isin(cell_fold, left_out)
        w = np.zeros(len(cov), "float32")
        w[held] = w3.predict_weights(m, cov[held], base[held])
        return w

    tests = {"district_to_tambon": (dist_of_cell, obs.index.str[:4]),
             "province_to_tambon": (prov_of_cell, obs.index.str[:2])}

    def tambon_pred(w):
        return {t: np.nan_to_num(h.spread_to_tambons(w, kc, tam_of_cell, obs.groupby(ko).sum(), obs.index, keep).to_numpy())
                for t, (kc, ko) in tests.items()}

    # Outer forests: each fold predicted by the forest that left it out (= step 9)
    w_out = np.zeros(len(cov), "float32")
    for k in range(N_FOLDS):
        w_out += fit_predict([k])
    pred_out = tambon_pred(w_out)
    del w_out
    log(f"{year}: outer forests done")
    # Pair forests for nested CV+: left out folds k and k'
    pred_pair = {}
    for k in range(N_FOLDS):
        for k2 in range(k + 1, N_FOLDS):
            pred_pair[(k, k2)] = tambon_pred(fit_predict([k, k2]))
    log(f"{year}: pair forests done")

    y = obs.to_numpy().astype(float)
    ly = np.log1p(y)
    res, signed = {}, {}
    for test in tests:
        p = pred_out[test]
        r = ly - np.log1p(p)
        R = np.abs(r)
        signed[test] = pd.Series(r, index=obs.index)
        e = p - y
        out = {"point_check": {"median_APE": rd(100 * np.median(np.abs(e) / np.maximum(y, 1)), 2),
                               "pct_RMSE": rd(100 * np.sqrt((e ** 2).mean()) / y.mean(), 2)},
               "production_halfwidth_factor": {f"{int(100 * c)}%": rd(np.exp(kth(R, int(np.ceil(c * (len(R) + 1))))))
                                               for c in NOMINAL},
               "production_halfwidth_factor_bangkok": {f"{int(100 * c)}%": rd(np.exp(np.quantile(R[obs.index.str[:2] == BANGKOK], c)))
                                                       for c in NOMINAL},
               "production_halfwidth_factor_by_density": {f"{int(100 * c)}%": {q: rd(np.exp(np.quantile(R[quint == q], c))) for q in QUINTS}
                                                          for c in NOMINAL}}
        for c in NOMINAL:
            alpha = 1 - c
            cov_split = np.zeros(len(y), bool)
            w_split = np.zeros(len(y))
            cov_mond = np.zeros(len(y), bool)
            w_mond = np.zeros(len(y))
            cov_cvp = np.zeros(len(y), bool)
            w_cvp = np.zeros(len(y))
            for k in range(N_FOLDS):
                te = obs_fold == k
                cal = ~te
                q = kth(R[cal], int(np.ceil(c * (cal.sum() + 1))))
                cov_split[te] = R[te] <= q
                w_split[te] = 2 * q
                for g in QUINTS:
                    tg, cg = te & (quint == g), cal & (quint == g)
                    qg = kth(R[cg], int(np.ceil(c * (cg.sum() + 1))))
                    cov_mond[tg] = R[tg] <= qg
                    w_mond[tg] = 2 * qg
                # CV+ with the four other folds as training data
                inner = np.flatnonzero(cal)
                kj = obs_fold[inner]
                Rj = np.empty(len(inner))
                mu = np.empty((te.sum(), len(inner)))
                for k2 in range(N_FOLDS):
                    if k2 == k:
                        continue
                    pp = pred_pair[(min(k, k2), max(k, k2))][test]
                    sel = kj == k2
                    Rj[sel] = np.abs(ly[inner[sel]] - np.log1p(pp[inner[sel]]))
                    mu[:, sel] = np.log1p(pp[te])[:, None]
                n = len(inner)
                lo = kth(mu - Rj[None, :], int(np.floor(alpha * (n + 1))), axis=1)
                hi = kth(mu + Rj[None, :], int(np.ceil((1 - alpha) * (n + 1))), axis=1)
                cov_cvp[te] = (lo <= ly[te]) & (ly[te] <= hi)
                w_cvp[te] = hi - lo
                del mu
            label = f"{int(100 * c)}%"
            out[label] = {"split": coverage_table(cov_split, w_split, obs.index, quint, obs_fold),
                          "split_within_density_quintile": coverage_table(cov_mond, w_mond, obs.index, quint, obs_fold),
                          "cv_plus": coverage_table(cov_cvp, w_cvp, obs.index, quint, obs_fold)}
        res[f"{test}_{year}"] = out
        log(f"{test} {year}: " + " ".join(f"{m} {out[l][m]['coverage']:.3f}" for l in ("50%", "90%") for m in ("split", "cv_plus")))
    return res, signed, quint, obs.index


def part_b(cov_base, settled, tambons, keys, signed, dens_q, T, shape):
    """Intervals for the 2 km share of the 2024 registry layers and the 2025
    census-adjusted layer."""
    tam_of_cell, dist_of_cell, prov_of_cell = keys
    year = 2024
    dopa_all = pd.read_parquet(INTERIM / "dopa_tambon.parquet")
    dopa = dopa_all[dopa_all.year == year]
    bad = set(dopa.loc[~dopa.in_polygons & (dopa["pop"] > 0), "tambon"].str[:4])
    cov = w3.load_covariates(settled, year)
    base = cov_base.bcount.to_numpy()
    X, y = w3.training_table(cov, settled, tambons, dopa[dopa.in_polygons])
    keepX = ~X.index.str[:4].isin(bad)
    X, y = X[keepX], y[keepX]

    # Distance of each settled cell to the nearest class P unit (as in step 6)
    cells = settled.cell.to_numpy()
    lon = T.c + (cells % shape[1] + 0.5) * T.a
    lat = T.f + (cells // shape[1] + 0.5) * T.e
    f = pd.read_csv(FACILITIES, low_memory=False)
    f = f[(f.in_2026 == True) & (f.public_access == True) & (f.class_z_2026 != True) & f.lon.notna()]
    f = f[f.type_2026 == "P"]
    # Units without a registry coordinate: centre of the buildings, as in step 6
    f = placement.place(f, placement.building_centres(settled, tambons, base, lon, lat))
    near = (a6.nearest_km(cKDTree(a6.unit_xyz(f.lon.to_numpy(), f.lat.to_numpy())), lon, lat) <= KM).astype("float64")

    # Control units and totals, as in step 4
    tidx = settled.idx.to_numpy()
    ntam = int(tambons.idx.max()) + 1
    tb = tambons.set_index("idx")
    units = pd.read_parquet(INTERIM / "nhso_units.parquet")
    units = units[units.year == year]
    prov_tab = pd.read_parquet(INTERIM / "nhso_prov.parquet")
    prov_tab = prov_tab[prov_tab.year == year]
    zones = pd.read_parquet(INTERIM / "zones.parquet")
    zones = zones[zones.year == year].set_index("district").zone
    units = units[units.province != "NA"]
    no_loc = units.catm6.isna() | (units.hcode == "XXXXX")
    to_prov = units[no_loc].groupby("province").m.sum()
    units = units[~no_loc].copy()
    units["zone"] = zones.reindex(units.district).to_numpy()
    other = prov_tab[(prov_tab.group == "OTHER") & (prov_tab.province != "NA")].set_index("province").m.add(to_prov, fill_value=0)

    zone_of_tam = np.full(ntam, "", object)
    zone_of_tam[tb.index.to_numpy()] = zones.reindex(tb.district).to_numpy()
    prov_of_tam = np.full(ntam, "", object)
    prov_of_tam[tb.index.to_numpy()] = tb.province.to_numpy()
    zcodes, zi = np.unique(zone_of_tam.astype(str), return_inverse=True)
    pcodes, pi = np.unique(prov_of_tam.astype(str), return_inverse=True)
    zone_prov = pd.Series(zcodes).map(lambda z: z[:2]).map({p: i for i, p in enumerate(pcodes)}).fillna(0).astype(int).to_numpy()
    UC = pd.Series(units[units.group == "UC"].groupby("zone").m.sum()).reindex(zcodes).fillna(0).to_numpy()
    STP = pd.Series(units[units.group == "STP"].groupby("zone").m.sum()).reindex(zcodes).fillna(0).to_numpy()
    OTH = other.reindex(pcodes).fillna(0).to_numpy()
    census = pd.read_csv(CENSUS_2025, dtype={"province": str}).set_index("province")["pop"].reindex(pcodes).to_numpy()
    R_prov = np.bincount(zone_prov, weights=UC + STP, minlength=len(pcodes)) + OTH
    has_reg = R_prov > 0
    factor = np.where(has_reg, census / np.where(has_reg, R_prov, 1), 0)

    def shares(W, A, fac):
        fW, fA = fac * W, fac * A
        zW = np.bincount(zi, weights=fW, minlength=len(zcodes))
        zA = np.bincount(zi, weights=fA, minlength=len(zcodes))
        pW = np.bincount(pi, weights=fW, minlength=len(pcodes))
        pA = np.bincount(pi, weights=fA, minlength=len(pcodes))
        rz = np.divide(zA, zW, out=np.zeros_like(zA), where=zW > 0)
        rp = np.divide(pA, pW, out=np.zeros_like(pA), where=pW > 0)
        n_uc, n_stp, n_oth = UC * rz, STP * rz, OTH * rp
        reg_p = np.bincount(zone_prov, weights=n_uc + n_stp, minlength=len(pcodes)) + n_oth
        return {"gridpop_all_2024": 100 * reg_p.sum() / R_prov.sum(),
                "gridpop_uc_2024": 100 * n_uc.sum() / UC.sum(),
                "gridpop_resident_2025": 100 * (factor * reg_p).sum() / (factor * R_prov).sum()}

    assert (np.bincount(zi, weights=np.bincount(tidx, minlength=ntam).astype(float))[(UC + STP) > 0] > 0).all()
    pools = {"district_iid": signed["district_to_tambon"].to_numpy(),
             "province_iid": signed["province_to_tambon"].to_numpy()}
    q_of_tam = np.full(ntam, -1)
    q_of_tam[tb.index.to_numpy()] = dens_q.reindex(tb.tambon).fillna(-1).astype(int).to_numpy()
    assert (q_of_tam[tb.index.to_numpy()] >= 0).all()
    by_q = {g: signed["district_to_tambon"].to_numpy()[signed["quint"] == g] for g in range(5)}
    rng = np.random.default_rng(SEED)
    draws = {p: {k: [] for k in ("gridpop_all_2024", "gridpop_uc_2024", "gridpop_resident_2025")}
             for p in list(pools) + ["district_within_density_quintile"]}
    seed_only = {k: [] for k in ("gridpop_all_2024", "gridpop_uc_2024", "gridpop_resident_2025")}
    checks = {}
    for s in range(N_SEEDS):
        seed = SEED + s
        rf = w3.fit(X, y, seed=seed)
        w = w3.predict_weights(rf, cov, base)
        if s == 0:
            w0 = np.load(INTERIM / f"weights_{year}.npy")
            checks["seed0_reproduces_weights_2024_max_rel_diff"] = float(np.max(np.abs(w - w0) / np.maximum(w0, 1e-9)))
            del w0
        W = np.bincount(tidx, weights=w, minlength=ntam)
        A = np.bincount(tidx, weights=w * near, minlength=ntam)
        one = np.ones(ntam)
        for k, val in shares(W, A, one).items():
            seed_only[k].append(val)
        if s == 0:
            checks["point_seed0"] = {k: round(val, 4) for k, val in shares(W, A, one).items()}
        for b in range(N_DRAWS):
            for pname, pool in pools.items():
                fac = np.exp(rng.choice(pool, size=ntam))
                for k, val in shares(W, A, fac).items():
                    draws[pname][k].append(val)
            eps = np.zeros(ntam)
            for g in range(5):
                m = q_of_tam == g
                eps[m] = rng.choice(by_q[g], size=m.sum())
            for k, val in shares(W, A, np.exp(eps)).items():
                draws["district_within_density_quintile"][k].append(val)
        log(f"part b seed {seed}: " + " ".join(f"{k} {seed_only[k][-1]:.3f}" for k in seed_only))

    def summ(x):
        x = np.asarray(x)
        return {"median": rd(np.median(x), 3), "ci95": [rd(np.percentile(x, 2.5), 3), rd(np.percentile(x, 97.5), 3)],
                "sd": rd(x.std(ddof=1), 4), "n": int(len(x))}

    out = {"point": checks["point_seed0"],
           "seed_only": {k: {"min": rd(min(x), 3), "max": rd(max(x), 3), "sd": rd(np.std(x, ddof=1), 4), "values": [rd(z, 4) for z in x]}
                         for k, x in seed_only.items()},
           "seeds_and_placement": {p: {k: summ(x) for k, x in d.items()} for p, d in draws.items()},
           "checks": checks}
    return out, {p: {k: np.asarray(x) for k, x in d.items()} for p, d in draws.items()}


def main():
    t_start = time.time()
    with rasterio.open(GRID_TIF) as src:
        T, shape = src.transform, (src.height, src.width)
    tambons = pd.read_parquet(INTERIM / "tambons.parquet")
    by_idx = tambons.set_index("idx")
    settled = pd.read_parquet(INTERIM / "settled.parquet")
    cov_base = pd.read_parquet(INTERIM / "covariates.parquet")
    dopa_all = pd.read_parquet(INTERIM / "dopa_tambon.parquet")
    tam_of_cell = by_idx.tambon.reindex(settled.idx.to_numpy()).to_numpy()
    keys = (tam_of_cell, pd.Series(tam_of_cell).str[:4].to_numpy(), pd.Series(tam_of_cell).str[:2].to_numpy())
    dens = (pd.Series(cov_base.barea.to_numpy()).groupby(tam_of_cell).sum() / by_idx.set_index("tambon").area_km2)
    out = {"method": {"score": "|log(1+y) - log(1+yhat)|", "nominal": list(NOMINAL), "folds": N_FOLDS,
                      "seed": SEED, "part_b_seeds": [SEED + s for s in range(N_SEEDS)], "part_b_draws_per_seed": N_DRAWS,
                      "part_b_km": KM, "network": "class P, 2026, open to the public (as step 6; units without a registry coordinate at the building centre of their tambon)"},
           "a_tambon_intervals": {}}
    signed24 = None
    for year in YEARS:
        res, signed, quint, idx = part_a(year, cov_base, settled, tambons, dopa_all, keys, dens)
        out["a_tambon_intervals"].update(res)
        OUTFILE.write_text(json.dumps(out, indent=1))
        if year == 2024:
            signed24 = signed
            signed24["quint"] = pd.Series(quint).map({q: i for i, q in enumerate(QUINTS)}).to_numpy()
            # density quintile of every tambon, with the cut points of the tested tambons
            edges = np.quantile(dens.reindex(idx).to_numpy(), [0, .2, .4, .6, .8, 1])
            edges[0], edges[-1] = -np.inf, np.inf
            dens_q = pd.Series(pd.cut(dens, edges, labels=False), index=dens.index)
    b, draws = part_b(cov_base, settled, tambons, keys, signed24, dens_q, T, shape)
    # Gap split (Table 5): placement part = WorldPop at census totals minus the census-adjusted layer
    acc = pd.read_csv(OUT / "validation" / "access.csv")
    acc = acc[acc.network == "class_P"].set_index("layer")[f"within_{KM}km_pct"]
    gap = {}
    for wp in ("worldpop_2020", "worldpop_2025"):
        if wp not in acc:
            continue
        fixed_total, fixed_cen = float(acc[wp]), float(acc[f"{wp}_at_census_province_totals"])
        for p, d in draws.items():
            res = d["gridpop_resident_2025"]
            gap.setdefault(wp, {})[p] = {
                "total_gap": {"point": rd(fixed_total - b["point"]["gridpop_resident_2025"], 3),
                              "ci95": [rd(np.percentile(fixed_total - res, 2.5), 3), rd(np.percentile(fixed_total - res, 97.5), 3)]},
                "province_totals_part": rd(fixed_total - fixed_cen, 3),
                "placement_part": {"point": rd(fixed_cen - b["point"]["gridpop_resident_2025"], 3),
                                   "ci95": [rd(np.percentile(fixed_cen - res, 2.5), 3), rd(np.percentile(fixed_cen - res, 97.5), 3)]}}
    if "building_count_at_census_province_totals" in acc:
        bc = float(acc["building_count_at_census_province_totals"])
        res = draws["district_iid"]["gridpop_resident_2025"]
        gap["census_adjusted_minus_building_counts"] = {
            "point": rd(b["point"]["gridpop_resident_2025"] - bc, 3),
            "ci95": [rd(np.percentile(res - bc, 2.5), 3), rd(np.percentile(res - bc, 97.5), 3)]}
    b["gap_split"] = gap
    b["fixed_layers_from_access_csv"] = {k: rd(float(x), 3) for k, x in acc.items()}
    b["checks"]["access_csv_gridpop"] = {k: rd(float(acc[k]), 4) for k in b["point"] if k in acc}
    out["b_access_2km"] = b
    out["minutes"] = round((time.time() - t_start) / 60, 1)
    OUTFILE.write_text(json.dumps(out, indent=1))
    log("done")
    print(json.dumps(out["b_access_2km"]["seeds_and_placement"], indent=1))
    print(json.dumps(out["b_access_2km"]["gap_split"], indent=1))


if __name__ == "__main__":
    main()
