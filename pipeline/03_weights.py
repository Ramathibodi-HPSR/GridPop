"""Step 3: random-forest weights (after WorldPop's method, Stevens et al. 2015).

For each year, a random forest learns the log of a rate from tambon means of
the covariates (step 2, plus night-time lights for the year, added on 25 Nov
2026 after the test in step 10), using DOPA registered population by tambon (the finest
complete count). The rate is people per building (TARGET), chosen over people
per settled km2 and per m2 of footprint by the hold-out test in 05_validate.py.
The forest then predicts the rate for every settled cell; rate x the cell's
building count is the cell's weight. Step 4 spreads NHSO counts over cells in
proportion to these weights within each control unit.

R2 in rf_<year>.json is for the log rate, so it is not comparable across
targets: most of the variation in people is carried by the building count
itself. Compare targets with V3 in 05_validate.py.

Tambons in Bangkok districts where DOPA counts new khwaeng that the boundary
layer lacks are left out of training (their counts and polygons differ).

Outputs (data/interim/):
  weights_<year>.npy        float32 weight per settled cell
  rf_<year>.json            out-of-bag R2, cross-validated R2 by province
                            groups, covariate importance
"""
import json
import sys

import numpy as np
import pandas as pd
import rasterio
from sklearn.ensemble import RandomForestRegressor
from sklearn.model_selection import GroupKFold

from config import GRID_TIF, INTERIM, NIGHT_LIGHTS, SEED, YEARS

N_TREES = 500
# Production target, chosen by the hold-out test in 05_validate.py (V3)
TARGET = "per_building"


def load_covariates(settled, year):
    """The 17 covariates of step 2 plus night-time lights for the year (VIIRS
    annual radiance, gas flares and volcanoes filtered, from WorldPop's
    covariate archive; 2023 with the 2024 counts, 2020 with the 2019 counts),
    missing values set to the median. Percy chose to add the lights on 25 Nov 2026 after step 10 showed
    small gains outside Bangkok."""
    cov = pd.read_parquet(INTERIM / "covariates.parquet")
    with rasterio.open(GRID_TIF) as g, rasterio.open(NIGHT_LIGHTS[year]) as src:
        assert src.transform.almost_equals(g.transform) and src.shape == g.shape, NIGHT_LIGHTS[year].name
        ntl = src.read(1).ravel()[settled.cell.to_numpy()].astype("float32")
        if src.nodata is not None:
            ntl[ntl == src.nodata] = np.nan
    cov["ntl"] = ntl
    return cov.fillna(cov.median())


def cell_area(settled, tambons):
    """km2 of each settled cell (tambon area / tambon cells is exact enough:
    rows differ by under 0.1% within a tambon)."""
    a = (tambons.area_km2 / tambons.cells).to_numpy()
    lut = np.zeros(tambons.idx.max() + 1, "float32")
    lut[tambons.idx.to_numpy()] = a
    return lut[settled.idx.to_numpy()]


def unit_means(cov, ids):
    g = cov.groupby(ids, sort=True).mean()
    return g


def base_measure(cov, area, target):
    """What the model's rate is per: settled km2 (density), Google building
    (per_building) or m2 of building footprint (per_area)."""
    return {"density": area, "per_building": cov.bcount.to_numpy(),
            "per_area": cov.barea.to_numpy()}[target]


def training_table(cov, settled, tambons, dopa, level="tambon", target=TARGET):
    """Covariate means and the log rate (people per unit of the base measure)
    for each unit at `level` (tambon or district)."""
    t = tambons.set_index("idx")
    key = t[level].reindex(settled.idx.to_numpy()).to_numpy()
    X = unit_means(cov, key)
    area = pd.Series(base_measure(cov, cell_area(settled, tambons), target)).groupby(key).sum()
    if level == "tambon":
        pop = dopa.set_index("tambon")["pop"]
    else:
        pop = dopa.groupby(dopa.tambon.str[:4])["pop"].sum()
    y = np.log(pop.reindex(X.index) / area.reindex(X.index))
    ok = np.isfinite(y)
    return X[ok], y[ok]


def fit(X, y, seed=SEED):
    rf = RandomForestRegressor(n_estimators=N_TREES, max_features=1 / 3, min_samples_leaf=2,
                               oob_score=True, n_jobs=-1, random_state=seed)
    rf.fit(X, y)
    return rf


def predict_weights(rf, cov, base, batch=1_000_000):
    """Cell weight = predicted rate x the cell's base measure."""
    out = np.empty(len(cov), "float32")
    for s in range(0, len(cov), batch):
        out[s:s + batch] = np.exp(rf.predict(cov.iloc[s:s + batch])) * base[s:s + batch]
    return out


def main(years=YEARS):
    settled = pd.read_parquet(INTERIM / "settled.parquet")
    tambons = pd.read_parquet(INTERIM / "tambons.parquet")
    dopa_all = pd.read_parquet(INTERIM / "dopa_tambon.parquet")
    area = cell_area(settled, tambons)
    for year in years:
        cov = load_covariates(settled, year)
        dopa = dopa_all[dopa_all.year == year]
        bad_districts = set(dopa.loc[~dopa.in_polygons & (dopa["pop"] > 0), "tambon"].str[:4])
        X, y = training_table(cov, settled, tambons, dopa[dopa.in_polygons])
        keep = ~X.index.str[:4].isin(bad_districts)
        X, y = X[keep], y[keep]
        rf = fit(X, y)
        # Cross-validation with whole provinces held out
        groups = X.index.str[:2]
        pred = np.empty(len(y))
        for tr, te in GroupKFold(n_splits=5).split(X, y, groups):
            m = RandomForestRegressor(n_estimators=200, max_features=1 / 3, min_samples_leaf=2,
                                      n_jobs=-1, random_state=SEED).fit(X.iloc[tr], y.iloc[tr])
            pred[te] = m.predict(X.iloc[te])
        cv_r2 = 1 - np.sum((y - pred) ** 2) / np.sum((y - y.mean()) ** 2)
        w = predict_weights(rf, cov, base_measure(cov, area, TARGET))
        np.save(INTERIM / f"weights_{year}.npy", w)
        info = {"year": year, "target": TARGET, "tambons_trained": int(len(y)), "oob_r2": round(rf.oob_score_, 4),
                "cv_r2_province_groups": round(float(cv_r2), 4),
                "importance": dict(sorted(zip(X.columns, rf.feature_importances_.round(4)),
                                          key=lambda kv: -kv[1]))}
        (INTERIM / f"rf_{year}.json").write_text(json.dumps(info, indent=1, default=float))
        print(json.dumps(info, indent=1, default=float))


if __name__ == "__main__":
    main(tuple(int(a) for a in sys.argv[1:]) or YEARS)
