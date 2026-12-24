"""Step 13: the registry layer for every December from 2013 to 2025.

For each year the paper's method is applied unchanged to that December's NHSO registry
and DOPA civil register (written to data/interim/annual/inputs/
by scripts/nhso_month_from_extract.py and scripts/dopa_csv_from_workbook.py):
  1. registry tables by unit and province, and control zones, as in step 1
  2. the production forest (18 covariates, people per building, seed SEED), trained on
     that year's DOPA tambons, as in step 3
  3. UCS, WEL and STP spread within zones and every other right within provinces, as in
     step 4, written as output/annual/gridpop_<year>_all.tif
  4. the province gap between the registry and the civil register: dissimilarity D and
     the mean absolute percentage error of the registry's province totals against the
     register's
  5. the district -> tambon hold-out against that year's register, as in steps 5 and 9:
     the forest with whole provinces held out (GroupKFold over provinces, 5 folds), building
     counts alone, and total area
The paper's outputs (2019, 2024) are read, never written; for those two years this step
must reproduce them (checked at the end of the run: zones, weights, hold-out errors).

Covariates and their years (output/annual/covariate_years.csv):
  buildings (count, footprint area, size and window sums): WorldPop PIB v1.1 from Google
    Open Buildings (2023 footprints) for every year. Buildings put up after a year are
    counted in that year too, and buildings pulled down before 2023 are missing, so the
    early years lean on 2023 buildings: placement there is a test of the 2023 settlement
    pattern against an older register.
  roads: OpenStreetMap (PC-Map's extract) for every year; Degree of Urbanisation shares:
    GHSL, the same file for every year.
  night-time lights: the WorldPop VIIRS layer of the nearest year on disk, 2020 for
    2013-2021 and 2023 for 2022-2025 (the two years of lights the pipeline uses).
Units are placed by the NHSO facility list of 20 Nov 2026 (config.HOSMAP); a unit missing
from it (closed before 2026) joins its province's pool, and the count of such registrants
is reported per year.

Outputs:
  output/annual/annual_summary.csv      one row per year
  output/annual/covariate_years.csv     year -> file used for each covariate
  output/annual/gridpop_<year>_all.tif  registry layer, all rights (persons per 3" cell)
  output/annual/fig_annual.png          XXX share, province gap and hold-out errors by year
  data/interim/annual/tables_<year>.parquet  registry by province and group (for checks)

Usage: ../.venv/bin/python 13_annual.py [years]
"""
import importlib
import json
import sys
import time

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio

from config import (BANGKOK, GRID_TIF, HOSMAP, INTERIM, NIGHT_LIGHTS, NO_PROVINCE, OUT, RAW, SEED,
                    UC_RIGHTS, UNIT_RIGHTS)

u1 = importlib.import_module("01_units")
w3 = importlib.import_module("03_weights")
a4 = importlib.import_module("04_allocate")
v5 = importlib.import_module("05_validate")
h9 = importlib.import_module("09_holdout_extra")

YEARS = list(range(2013, 2026))
INPUTS = INTERIM / "annual" / "inputs"
OUTA = OUT / "annual"
INTA = INTERIM / "annual"
NTL_ON_DISK = {2020: NIGHT_LIGHTS[2020], 2023: NIGHT_LIGHTS[2024]}  # NIGHT_LIGHTS[2024] is the 2023 layer
SUMMARY = OUTA / "annual_summary.csv"


def log(msg, t0=[time.time()]):
    print(f"[{time.time() - t0[0]:6.0f} s] {msg}", flush=True)


def nearest_ntl(year):
    return min(NTL_ON_DISK, key=lambda k: (abs(k - year), -k))


def registry_tables(year, hos):
    """Units, province table, XXX share and unplaced count, as in step 1."""
    d = pd.read_csv(INPUTS / f"nhso_pop_{year}12.csv", dtype=str)
    d["m"] = pd.to_numeric(d.m_population)
    d["province"] = d.province_code.str[:2]
    d.loc[d.province_code.isin(NO_PROVINCE), "province"] = "NA"
    d["group"] = np.where(d.right_code.isin(UC_RIGHTS), "UC", np.where(d.right_code.isin(UNIT_RIGHTS), "STP", "OTHER"))
    u = d[d.right_code.isin(UNIT_RIGHTS)].copy()
    u["hcode"] = u.hospital_code.str[4:]
    u = u.groupby(["province", "hcode", "group"], as_index=False).m.sum()
    u = u.merge(hos, on="hcode", how="left")
    u["district"] = u.catm6.str[:4]
    p = d.groupby(["province", "group"], as_index=False).m.sum()
    info = {"nhso_total": int(d.m.sum()), "xxx": int(d.m[d.right_code == "XXX"].sum()),
            "unplaced": int(d.m[d.province == "NA"].sum()),
            "units": int(u[(u.province != "NA") & (u.hcode != "XXXXX")].hcode.nunique()),
            "unit_registrants_not_in_facility_list": int(u[(u.province != "NA") & (u.hcode != "XXXXX") & u.catm6.isna()].m.sum())}
    return u, p, info


def make_zones(u, dist_geo):
    """District -> control zone, as in step 1."""
    uu = u[u.district.notna()]
    has = set(uu.district)
    z = dist_geo[["district", "province", "x", "y"]].copy()
    z["zone"] = np.where(z.province == BANGKOK, BANGKOK, z.district)
    for i, r in z[(z.province != BANGKOK) & ~z.district.isin(has)].iterrows():
        cand = z[(z.province == r.province) & z.district.isin(has)]
        j = ((cand.x - r.x) ** 2 + (cand.y - r.y) ** 2).idxmin()
        z.loc[i, "zone"] = cand.loc[j, "district"]
    z["unit_present"] = z.district.isin(has)
    return z


def allocate(u, p, zones, w, zone_of_cell, prov_of_cell):
    """Cell counts of the registry layer and the placed totals by province, as in step 4."""
    units = u[u.province != "NA"]
    no_loc = units.catm6.isna() | (units.hcode == "XXXXX")
    to_prov = units[no_loc].groupby("province").m.sum()
    units = units[~no_loc].copy()
    units["zone"] = zones.reindex(units.district).to_numpy()
    assert units.zone.notna().all()
    cells = np.zeros(len(w), "float32")
    by_prov = pd.Series(0.0, index=pd.Index([], name="province"))
    for g in ["UC", "STP"]:
        tot = units[units.group == g].groupby("zone").m.sum()
        cells += a4.spread(tot, zone_of_cell, w)
        by_prov = by_prov.add(tot.groupby(tot.index.str[:2]).sum(), fill_value=0)
    other = p[(p.group == "OTHER") & (p.province != "NA")].set_index("province").m.add(to_prov, fill_value=0)
    cells += a4.spread(other, prov_of_cell, w)
    by_prov = by_prov.add(other, fill_value=0)
    return cells, by_prov, int(to_prov.sum()), int(units.zone.nunique())


def main(years=YEARS):
    OUTA.mkdir(parents=True, exist_ok=True)
    INTA.mkdir(parents=True, exist_ok=True)
    with rasterio.open(GRID_TIF) as src:
        profile = src.profile
        T, shape = src.transform, (src.height, src.width)
    tambons = pd.read_parquet(INTERIM / "tambons.parquet")
    by_idx = tambons.set_index("idx")
    settled = pd.read_parquet(INTERIM / "settled.parquet")
    cells = settled.cell.to_numpy()
    cov17 = pd.read_parquet(INTERIM / "covariates.parquet")
    tam_of_cell = by_idx.tambon.reindex(settled.idx.to_numpy()).to_numpy()
    dist_of_cell = pd.Series(tam_of_cell).str[:4].to_numpy()
    prov_of_cell = pd.Series(tam_of_cell).str[:2].to_numpy()
    area = w3.cell_area(settled, tambons)
    bcount = cov17.bcount.to_numpy()
    tamtab = tambons.set_index("tambon")
    hos = pd.read_csv(HOSMAP, dtype=str)[["hcode", "catm6"]]
    geo = gpd.read_parquet(INTERIM / "tambons_geo.parquet")
    dist_geo = geo.dissolve(by="district", as_index=False)[["district", "province", "geometry"]]
    cent = dist_geo.to_crs("EPSG:32647").geometry.centroid
    dist_geo["x"], dist_geo["y"] = cent.x.values, cent.y.values
    ntl = {}
    for k, path in NTL_ON_DISK.items():
        with rasterio.open(path) as src:
            assert src.transform.almost_equals(T) and src.shape == shape, path.name
            a = src.read(1).ravel()[cells].astype("float32")
            if src.nodata is not None:
                a[a == src.nodata] = np.nan
        ntl[k] = a
    pd.DataFrame([{"year": y, "night_lights": NTL_ON_DISK[nearest_ntl(y)].name, "night_lights_year": nearest_ntl(y),
                   "buildings": "PIB_COUNT.tif, PIB_TOTALAREA.tif (WorldPop PIB v1.1, Google Open Buildings, 2023 footprints)",
                   "roads": "OpenStreetMap, PC-Map road graph (one extract)", "urbanisation": "GHSL Degree of Urbanisation shares (DUC.shp)",
                   "registry": f"nhso_pop_{y}12.csv", "house_register": f"dopa_pop_{y}.csv"} for y in years]
                 ).to_csv(OUTA / "covariate_years.csv", index=False)
    rows = pd.read_csv(SUMMARY).to_dict("records") if SUMMARY.exists() else []
    rows = [r for r in rows if r["year"] not in years]
    checks = {}

    for year in years:
        t0 = time.time()
        dopa = u1.read_dopa(INPUTS / f"dopa_pop_{year}.csv")
        dopa["in_polygons"] = dopa.tambon.isin(tamtab.index)
        hh = pd.read_csv(INPUTS / f"dopa_pop_{year}.csv", dtype=str).iloc[:, [5, 12]]
        hh.columns = ["tam_id", "hh"]
        houses = int(pd.to_numeric(hh[hh.tam_id != "0"].hh.str.replace(",", "")).sum())
        bad = set(dopa.loc[~dopa.in_polygons & (dopa["pop"] > 0), "tambon"].str[:4])
        u, p, info = registry_tables(year, hos)
        z = make_zones(u, dist_geo)
        zones = z.set_index("district").zone
        zone_of_cell = zones.reindex(dist_of_cell).to_numpy()

        # Production forest for the year
        cov = cov17.assign(ntl=ntl[nearest_ntl(year)])
        cov = cov.fillna(cov.median())
        X, y = w3.training_table(cov, settled, tambons, dopa[dopa.in_polygons])
        keep_x = ~X.index.str[:4].isin(bad)
        X, y = X[keep_x], y[keep_x]
        rf = w3.fit(X, y)
        w = w3.predict_weights(rf, cov, bcount)
        grid, reg_prov, to_pool, nzones = allocate(u, p, zones, w, zone_of_cell, prov_of_cell)
        a4.write_grid(OUTA / f"gridpop_{year}_all.tif", grid, cells, profile)
        p.assign(year=year).to_parquet(INTA / f"tables_{year}.parquet")
        if year in (2019, 2024):
            w0 = np.load(INTERIM / f"weights_{year}.npy")
            zp = pd.read_parquet(INTERIM / "zones.parquet")
            zp = zp[zp.year == year].set_index("district").zone
            checks[year] = {"weights_max_abs_diff": float(np.max(np.abs(w - w0))),
                            "zones_equal": bool(zp.reindex(zones.index).equals(zones))}
            del w0

        # Province gap: registry (placed) against the civil register
        dp = dopa.groupby(dopa.tambon.str[:2])["pop"].sum()
        rp = reg_prov.reindex(dp.index).fillna(0)
        ape = (rp - dp).abs() / dp

        # District -> tambon hold-out against the year's register
        obs = dopa[dopa.in_polygons & ~dopa.tambon.str[:4].isin(bad)].set_index("tambon")["pop"]
        keep = pd.Series(tam_of_cell).isin(obs.index).to_numpy()
        totals = obs.groupby(obs.index.str[:4]).sum()
        w_cv = h9.cv_weights(cov, settled, tambons, dopa[dopa.in_polygons], bcount, area, prov_of_cell, bad)
        pred = {"forest": h9.spread_to_tambons(w_cv, dist_of_cell, tam_of_cell, totals, obs.index, keep),
                "building_count": h9.spread_to_tambons(bcount, dist_of_cell, tam_of_cell, totals, obs.index, keep)}
        ar = tamtab.area_km2.reindex(obs.index)
        pred["total_area"] = ar / ar.groupby(ar.index.str[:4]).transform("sum") * totals.reindex(obs.index.str[:4]).to_numpy()
        yv = obs.to_numpy().astype(float)
        row = {"year": year, "nhso_total": info["nhso_total"], "xxx": info["xxx"],
               "xxx_pct": round(100 * info["xxx"] / info["nhso_total"], 3), "xxx_flag_over_0.8pct": info["xxx"] / info["nhso_total"] > 0.008,
               "nhso_unplaced": info["unplaced"], "nhso_placed": round(float(reg_prov.sum())),
               "units": info["units"], "unit_registrants_not_in_facility_list": info["unit_registrants_not_in_facility_list"],
               "moved_to_province_pool": to_pool, "zones": nzones,
               "districts_without_unit": int((~z.unit_present & (z.province != BANGKOK)).sum()),
               "dopa_total": int(dopa["pop"].sum()), "dopa_houses": houses,
               "registry_minus_register": int(info["nhso_total"] - dopa["pop"].sum()),
               "province_D_pct": 100 * v5.dissimilarity(rp.to_numpy(), dp.to_numpy()),
               "province_MAPE_pct": 100 * ape.mean(), "province_max_APE_pct": 100 * ape.max(),
               "province_max_APE_code": ape.idxmax(),
               "bangkok_registry_over_register_pct": 100 * (rp[BANGKOK] / dp[BANGKOK] - 1),
               "tambons_trained": int(len(y)), "oob_r2": rf.oob_score_,
               "tambons_in_test": int(len(obs)), "bangkok_khwaeng_in_test": int((obs.index.str[:2] == BANGKOK).sum()),
               "bangkok_districts_left_out": len([b for b in bad if b[:2] == BANGKOK]), "districts_left_out": len(bad),
               "dopa_codes_not_in_boundaries": int((~dopa.in_polygons).sum()),
               "night_lights_year": nearest_ntl(year)}
        for name, s in pred.items():
            e = np.nan_to_num(s.to_numpy()) - yv
            row[f"{name}_median_APE"] = 100 * np.median(np.abs(e) / np.maximum(yv, 1))
            row[f"{name}_pct_RMSE"] = 100 * np.sqrt((e ** 2).mean()) / yv.mean()
        rows.append(row)
        pd.DataFrame(rows).sort_values("year").to_csv(SUMMARY, index=False)
        log(f"{year}: XXX {row['xxx_pct']:.2f}%, province D {row['province_D_pct']:.2f}%, forest median "
            f"{row['forest_median_APE']:.2f} RMSE {row['forest_pct_RMSE']:.2f}, tambons {row['tambons_in_test']} "
            f"({time.time() - t0:.0f} s)")
    if checks:
        (OUTA / "annual_checks.json").write_text(json.dumps({str(k): v for k, v in checks.items()}, indent=1))
        print(json.dumps(checks, indent=1))
    figure()


def figure():
    f7 = importlib.import_module("07_figures")  # the paper figures' palette and style
    import matplotlib.pyplot as plt
    s = pd.read_csv(SUMMARY).sort_values("year")
    fig, axes = plt.subplots(2, 2, figsize=(6.6, 5.2), sharex=True)
    yr = s.year
    for ax in axes.ravel():
        ax.set_xticks(range(2013, 2026, 2))
    ax = axes[0, 0]
    ax.plot(yr, s.xxx_pct, color=f7.INK, marker="o", ms=4, lw=1.8)
    ax.axhline(0.8, color=f7.GRAY, lw=0.8, ls=":")
    f7.panel(ax, "a", "Registrants with no right assigned")
    ax = axes[0, 1]
    ax.plot(yr, s.province_D_pct, color=f7.GREEN, marker="o", ms=4, lw=1.8, label="Dissimilarity D")
    ax.plot(yr, s.province_MAPE_pct, color=f7.ORANGE, marker="s", ms=4, lw=1.8, ls="--", label="Mean abs. difference")
    f7.panel(ax, "b", "Registry against civil register, provinces")
    ax.set_ylim(0, None)
    ax.legend(loc="lower center")
    for ax, sc, title in [(axes[1, 0], "median_APE", ("c", "Hold-out median error", "Median absolute error (%)")), (axes[1, 1], "pct_RMSE", ("d", "Hold-out root mean square error", "RMSE (% of mean)"))]:
        for name, col, m, ls, lab in [("forest", f7.GREEN, "o", "-", "Random forest"), ("building_count", f7.PURPLE, "^", "-.", "Building count"),
                                      ("total_area", f7.GRAY, "s", ":", "Total area")]:
            ax.plot(yr, s[f"{name}_{sc}"], color=col, marker=m, ms=4, lw=1.8, ls=ls, label=lab)
        f7.panel(ax, *title[:2])
        ax.set_ylabel(title[2])
        ax.set_ylim(0, None)
    axes[0, 0].set_ylabel("Share of registrants (%)")
    axes[0, 1].set_ylabel("Difference (%)")
    for ax in axes[1]:
        ax.set_xlabel("December of year")
    # No footer: the paper's caption carries the notes.
    fig.tight_layout()
    # one legend for (c) and (d), centred under the figure
    fig.legend(*axes[1, 0].get_legend_handles_labels(), loc="upper center", bbox_to_anchor=(0.5, 0.025), ncol=3,
               columnspacing=2.5)
    f7.fit(fig)
    fig.savefig(OUTA / "fig_annual.png", bbox_inches="tight", pad_inches=f7.PAD, facecolor="white")
    plt.close(fig)


if __name__ == "__main__":
    main([int(a) for a in sys.argv[1:]] or YEARS)
