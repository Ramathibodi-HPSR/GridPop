"""Every number draft 3 of the GridPop paper cites, recomputed from three runs, 26 Nov 2026:
  v1  the run behind draft 3: June 2020 registry, December 2020 house register
      (output/xx_v1_20261125/, data/interim/xx_v1_20261125/)
  v2  December 2020 registry, PC-Map facility list, no Nong Khai-Bueng Kan merge
      (output/xx_v2_20261126/, data/interim/xx_v2_20261126/)
  v3  December 2019 for both registers in place of 2020 (Percy, 26 Nov 2026 09:24),
      the current outputs
Every number that referred to 2020 is mapped onto the early year of each run (2020 in v1
and v2, 2019 in v3); everything about 2024 and the census is the same row in all three.

Draft 3: vault, 02 Output/01 Journal Article/GridPop/01_Manuscript/GridPop Manuscript.md
(read only). Each row gives the value as cited, the value recomputed from the v1 run
(so the row shows whether the recomputation reproduces the draft), the value from the
current run, and the source file. One-decimal figures come from unrounded tables
(province, zone and tambon CSVs) wherever one exists; where only a rounded JSON holds
the value, the row says so and flags a tie at the cited precision (a stored ...5).
Numbers taken from outside sources (NSO, NHSO reports, the press) are listed with
source "external" and are not recomputed. Rows of kind "text" are wording that the v3
inputs make wrong. The first version of this script (commit 19f58bd) wrote
v2_vs_draft3_numbers.csv for v1 against v2 only.

Northeast ranges. Draft 3 says the registers counted "10% to 26%" more than the census in
"much of the Northeast" and WorldPop "15% to 45%" fewer. Over the 20 provinces with codes
30-49 these are reproduced by a threshold rule: the provinces where a register is 10% or
more above the census (house register 10.0 to 26.4, registry 10.3 to 25.0) and where
WorldPop is 15% or more below it (15.1 to 45.3); the lower ends are the thresholds, not
extremes. The rows ne_* give, under that stated rule, the number of provinces and the range
for each source, and the median over all 20. They compare December 2024 with the census, so
the early year does not enter them.

Usage: .venv/bin/python scripts/diff_draft3_numbers.py
Output: output/validation/v3_vs_draft3_numbers.csv
"""
import csv
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RUNS = {"v1_draft3": (ROOT / "output" / "xx_v1_20261125", ROOT / "data" / "interim" / "xx_v1_20261125", 2020),
        "v2_dec2020": (ROOT / "output" / "xx_v2_20261126", ROOT / "data" / "interim" / "xx_v2_20261126", 2020),
        "v3_dec2019": (ROOT / "output", ROOT / "data" / "interim", 2019)}
CENSUS = ROOT / "data" / "gridded_pop" / "census" / "census_2025_province.csv"
OUTFILE = ROOT / "output" / "validation" / "v3_vs_draft3_numbers.csv"
BMR = ["10", "11", "12", "13", "73", "74"]  # Bangkok and its five neighbouring provinces
NORTHEAST = [str(p) for p in range(30, 50)]


def D(a, b):
    a, b = np.asarray(a, float), np.asarray(b, float)
    return 0.5 * np.abs(a / a.sum() - b / b.sum()).sum()


def errs(pred, obs):
    pred, obs = np.asarray(pred, float), np.asarray(obs, float)
    e = pred - obs
    ape = np.abs(e) / np.maximum(obs, 1)
    return {"MAPE": 100 * ape.mean(), "median_APE": 100 * np.median(ape), "share_over_25": 100 * np.mean(ape > 0.25),
            "pct_RMSE": 100 * np.sqrt((e ** 2).mean()) / obs.mean(),
            "R2": 1 - (e ** 2).sum() / ((obs - obs.mean()) ** 2).sum(), "D": 100 * D(pred, obs)}


def compute(out, interim, early):
    """All pipeline numbers draft 3 cites, unrounded where the tables allow. Keys of the
    early year end in _early."""
    val = out / "validation"
    years = ((early, "early"), (2024, "2024"))
    S = json.loads((val / "summary.json").read_text())
    H = json.loads((val / "holdout_extra.json").read_text())
    S04 = {g: json.loads((out / f"04_summary_{y}.json").read_text()) for y, g in years}
    S08 = json.loads((out / "08_summary.json").read_text())
    I01 = json.loads((interim / "01_summary.json").read_text())
    RF = {g: json.loads((interim / f"rf_{y}.json").read_text()) for y, g in years}
    C = json.loads((val / "covariate_test.json").read_text())
    census = pd.read_csv(CENSUS, dtype={"province": str}).set_index("province")["pop"]
    p24 = pd.read_csv(val / "province_2024.csv", dtype={"tambon": str}).set_index("tambon")
    t = {g: pd.read_csv(val / f"tambon_{y}.csv", dtype={"tambon": str}).set_index("tambon") for y, g in years}
    z = {g: pd.read_csv(val / f"zones_{y}.csv", dtype={"Unnamed: 0": str}).set_index("Unnamed: 0") for y, g in years}
    rf = pd.read_csv(val / "resident_factors.csv", dtype={"Unnamed: 0": str}).set_index("Unnamed: 0")
    acc = pd.read_csv(val / "access.csv")
    acc = acc[acc.network == "class_P"].set_index("layer")
    v3 = pd.read_csv(val / f"v3_tambon_{early}.csv", dtype={"tambon": str}).set_index("tambon")
    zones = pd.read_parquet(interim / "zones.parquet")
    units = pd.read_parquet(interim / "nhso_units.parquet")
    dopa = pd.read_parquet(interim / "dopa_tambon.parquet")
    k = {}

    for y, g in years:
        k[f"reg_total_{g}"] = S04[g]["nhso_total"]
        k[f"dopa_total_{g}"] = float(dopa[dopa.year == y]["pop"].sum())
        dy = dopa[dopa.year == y]
        k[f"bad_districts_{g}"] = len(set(dy.loc[~dy.in_polygons & (dy["pop"] > 0), "tambon"].str[:4]))
        k[f"zones_{g}"] = S04[g]["zones"]
        zz = zones[zones.year == y]
        k[f"districts_without_unit_{g}"] = int((~zz.unit_present & (zz.province != "10")).sum())
        k[f"unplaced_{g}"] = I01["nhso_unplaced"][str(y)]
        k[f"unplaced_pct_{g}"] = 100 * k[f"unplaced_{g}"] / k[f"reg_total_{g}"]
        k[f"uc_placed_{g}_m"] = S04[g]["placed"]["uc"] / 1e6
        k[f"other_placed_{g}_m"] = S04[g]["placed"]["other"] / 1e6
        k[f"other_share_{g}"] = 100 * S04[g]["placed"]["other"] / S04[g]["placed_nhso"]
        k[f"placed_{g}_m"] = S04[g]["placed_nhso"] / 1e6
        u = units[(units.year == y) & units.district.notna()]
        # the Bueng Kan unit (district 38xx) that carries Nong Khai's code (43): UCS, WEL and STP
        k[f"bueng_kan_unit_{g}"] = float(u[(u.province == "43") & (u.district.str[:2] == "38")].m.sum())
        # V4 dissimilarity from the tambon tables
        tt = t[g]
        for lev, key in [("province", tt.index.str[:2]), ("district", tt.index.str[:4]), ("tambon", tt.index)]:
            gg = tt.groupby(key).sum()
            k[f"D_nhso_dopa_{lev}_{g}"] = 100 * D(gg.nhso, gg.dopa)
            if "worldpop" in gg:
                k[f"D_nhso_wp_{lev}_{g}"] = 100 * D(gg.nhso, gg.worldpop)
        k[f"D_nhso_dopa_1km_{g}"] = 100 * S[f"V4_{y}"]["1km"]["nhso_vs_dopa"]
        k[f"D_nhso_wp_1km_{g}"] = 100 * S[f"V4_{y}"]["1km"]["nhso_vs_worldpop"]
        k[f"corr_nhso_wp_1km_{g}"] = S[f"V4_{y}"]["1km_log_corr"]["nhso_vs_worldpop"]
        # V2 zones
        zt = z[g]
        r = zt.ratio_vs_province
        off = np.abs(r - 1) > 0.10
        k[f"V2_national_ratio_{g}"] = (zt.uc.sum() + zt.stp.sum()) / zt.dopa.sum()
        k[f"V2_p10_{g}"], k[f"V2_p90_{g}"] = zt.ratio_unit_to_dopa.quantile([.1, .9])
        k[f"V2_share_zones_off_{g}"] = 100 * off.mean()
        k[f"V2_dopa_share_off_{g}"] = 100 * zt.dopa[off].sum() / zt.dopa.sum()
        cap = zz.assign(cap=zz.district.str[2:] == "01").groupby("zone").cap.any()
        above, below = zt.index[r > 1.10], zt.index[r < 0.90]
        k[f"V2_zones_above_{g}"], k[f"V2_zones_below_{g}"] = len(above), len(below)
        k[f"V2_above_capital_{g}"] = int(cap.reindex(above).fillna(False).sum())
        k[f"V2_below_capital_{g}"] = int(cap.reindex(below).fillna(False).sum())

    k["tambon_codes"] = I01["tambons"]
    k["settled_cells"] = I01["settled_cells"]
    d24 = dopa[dopa.year == 2024]
    k["tambon_match_pct"] = 100 * d24.in_polygons.mean()
    k["oob_r2_2024"], k["cv_r2_2024"], k["cv_r2_early"] = RF["2024"]["oob_r2"], RF["2024"]["cv_r2_province_groups"], RF["early"]["cv_r2_province_groups"]
    k["tambons_trained"] = RF["2024"]["tambons_trained"]
    k["tambons_trained_early"] = RF["early"]["tambons_trained"]
    k["dopa_municipal_share"] = 100 * S08["dopa_municipal_office_share"]
    k["census_municipal_share"] = 100 * S08["census_municipal_share"]
    k["reg_minus_dopa_2024_m"] = (k["reg_total_2024"] - k["dopa_total_2024"]) / 1e6

    # V1 province totals against the census (unrounded, from the province table)
    p = p24.reindex(census.index)
    for src in ("nhso", "dopa", "worldpop"):
        for m, x in errs(p[src], census).items():
            k[f"V1_{src}_{m}"] = x
        k[f"V1_{src}_total_m"] = p[src].sum() / 1e6
    k["census_total_m"] = census.sum() / 1e6
    for src in ("nhso", "dopa", "worldpop", "census"):
        col = p[src] if src != "census" else census
        k[f"bkk_{src}_m"] = col["10"] / 1e6
        k[f"bmr_{src}_m"] = col.reindex(BMR).sum() / 1e6
    for src in ("nhso", "dopa", "worldpop"):
        k[f"bkk_{src}_pct"] = 100 * (p[src]["10"] / census["10"] - 1)
        k[f"bmr_{src}_pct"] = 100 * (p[src].reindex(BMR).sum() / census.reindex(BMR).sum() - 1)
        for code, nm in [("51", "lamphun"), ("20", "chonburi"), ("85", "ranong"), ("83", "phuket")]:
            k[f"{nm}_{src}_pct"] = 100 * (p[src][code] / census[code] - 1)
        ne = 100 * (p[src].reindex(NORTHEAST) / census.reindex(NORTHEAST) - 1)
        k[f"ne_{src}_min"], k[f"ne_{src}_max"] = ne.min(), ne.max()
        k[f"ne_{src}_median"] = ne.median()
        sel = ne[ne >= 10] if src != "worldpop" else -ne[ne <= -15]
        k[f"ne_{src}_n_rule"], k[f"ne_{src}_lo_rule"], k[f"ne_{src}_hi_rule"] = len(sel), sel.min(), sel.max()
    k["bkk_nhso_vs_dopa_pct"] = 100 * (p.nhso["10"] / p.dopa["10"] - 1)
    k["bmr_gap_closed_pct"] = 100 * (k["bmr_nhso_m"] - k["bmr_dopa_m"]) / (k["bmr_census_m"] - k["bmr_dopa_m"])
    k["bkk_gap_closed_pct"] = 100 * (k["bkk_nhso_m"] - k["bkk_dopa_m"]) / (k["bkk_census_m"] - k["bkk_dopa_m"])
    k["bkk_census_minus_dopa_m"] = k["bkk_census_m"] - k["bkk_dopa_m"]
    k["census_minus_dopa_m"] = k["census_total_m"] - k["dopa_total_2024"] / 1e6
    k["D_resident_wp_province"] = 100 * D(census, p.worldpop)  # resident layer = census by province
    k["D_resident_wp_district"] = 100 * S08["D_resident_vs_worldpop2025"]["district"]
    k["D_resident_wp_1km"] = 100 * S08["D_resident_vs_worldpop2025"]["1km"]
    k["D_census_wp_province"] = k["V1_worldpop_D"]
    k["D_resident_prov_over_1km"] = 100 * k["D_resident_wp_province"] / k["D_resident_wp_1km"]
    k["V1_nhso_wins"] = sum([k["V1_nhso_median_APE"] < k["V1_dopa_median_APE"], k["V1_nhso_share_over_25"] < k["V1_dopa_share_over_25"],
                             k["V1_nhso_pct_RMSE"] < k["V1_dopa_pct_RMSE"], k["V1_nhso_R2"] > k["V1_dopa_R2"], k["V1_nhso_D"] < k["V1_dopa_D"]])

    # Census-adjusted layer (step 8), by province
    gap = rf.census - rf.registered
    k["resident_total_m"] = S08["resident_total"] / 1e6
    k["gap_total_m"] = S08["gap_total"] / 1e6
    k["provinces_factor_above_1"] = int((rf.factor > 1).sum())
    k["provinces_factor_below_1"] = int((rf.factor <= 1).sum())
    k["surplus_m"] = gap[gap > 0].sum() / 1e6
    k["deficit_m"] = -gap[gap < 0].sum() / 1e6
    k["bkk_surplus_m"] = gap["10"] / 1e6
    k["bkk_surplus_share"] = 100 * gap["10"] / gap[gap > 0].sum()
    k["bmr_surplus_share"] = 100 * gap.reindex(BMR).sum() / gap[gap > 0].sum()
    k["bmr_east_surplus_share"] = 100 * gap.reindex(BMR + ["20", "21", "24"]).sum() / gap[gap > 0].sum()
    k["factor_min"], k["factor_max"], k["factor_bkk"] = rf.factor.min(), rf.factor.max(), rf.factor["10"]
    k["factor_min_name"], k["factor_max_name"] = rf.factor.idxmin(), rf.factor.idxmax()
    k["largest_deficits"] = "; ".join(rf.name.reindex(gap.sort_values().index[:5]))

    # V3 hold-out (unrounded, from the tambon table)
    obs = v3.dopa
    for m in ["areal", "settled_area", "worldpop_2020", "building_area", "building_count",
              "rf_density_province_cv", "rf_per_area_province_cv", "rf_per_building_province_cv"]:
        for sc, x in errs(np.nan_to_num(v3[m]), obs).items():
            k[f"V3_{m}_{sc}"] = x
    k["V3_n"] = len(obs)
    k["V3_fifth"] = 100 * (1 - k["V3_rf_per_building_province_cv_pct_RMSE"] / k["V3_building_count_pct_RMSE"])
    # V3b-d: unrounded from holdout_extra_tambon.csv (written by step 9 since 26 Nov 2026),
    # else the two decimals of holdout_extra.json
    ht = val / "holdout_extra_tambon.csv"
    ht = pd.read_csv(ht, dtype={"tambon": str}) if ht.exists() else None
    for lab, test in [("V3b", f"V3b_province_to_tambon_{early}"), ("V3c", f"V3c_bangkok_city_to_khwaeng_{early}"),
                      ("V3d", "V3d_district_to_tambon_2024")]:
        for m, d in H[test].items():
            mm = "worldpop" if m.startswith("worldpop") else m
            if ht is not None:
                tt = ht[ht.test == test]
                e = errs(tt[m], tt.dopa)
                for sc in ("median_APE", "pct_RMSE", "R2", "D"):
                    k[f"{lab}_{mm}_{sc}"] = e[sc]
            else:
                for sc in ("median_APE", "pct_RMSE", "R2", "D"):
                    k[f"{lab}_{mm}_{sc}"] = d[sc] * (100 if sc == "D" else 1)
            k[f"{lab}_n"] = d["n"]

    # Table 4 and Section 4.3 (step 10): means over five seeds, three decimals stored
    if "summary" in C:
        sm = C["summary"]
        for y, g in years:
            for test in ("district_to_tambon", "province_to_tambon", "bangkok_city_to_khwaeng"):
                key = f"{test}_{y}"
                if key not in sm:
                    continue
                for name, d in sm[key].items():
                    for sc in ("median_APE", "pct_RMSE"):
                        k[f"T4_{test}_{g}_{name}_{sc}"] = d[sc]["mean"]
                        k[f"T4_{test}_{g}_{name}_{sc}_chg"] = d[sc]["change_from_base"]
                for sc in ("median_APE", "pct_RMSE"):
                    k[f"T4_{test}_{g}_sd_{sc}"] = sm[key]["base"][sc]["sd"]
        chg = lambda name, sc, tests, gs=("early", "2024"): [k[f"T4_{t}_{g}_{name}_{sc}_chg"] for t in tests for g in gs
                                                             if f"T4_{t}_{g}_{name}_{sc}_chg" in k]
        dp = ("district_to_tambon", "province_to_tambon")
        allt = dp + ("bangkok_city_to_khwaeng",)
        k["T4_ntl_medAPE_gain_min"], k["T4_ntl_medAPE_gain_max"] = -max(chg("ntl", "median_APE", dp)), -min(chg("ntl", "median_APE", dp))
        k["T4_ntl_medAPE_all_lower"] = int(all(x < 0 for x in chg("ntl", "median_APE", dp)))
        k["T4_ntl_rmse_gain_min"], k["T4_ntl_rmse_gain_max"] = -max(chg("ntl", "pct_RMSE", allt)), -min(chg("ntl", "pct_RMSE", allt))
        k["T4_ntl_rmse_all_lower"] = int(all(x < 0 for x in chg("ntl", "pct_RMSE", allt)))
        k["T4_bvol_medAPE_gain_max"] = -min(chg("bvol", "median_APE", dp))
        k["T4_bvol_rmse_all_higher"] = int(all(x > 0 for x in chg("bvol", "pct_RMSE", allt)))
        k["T4_bvol_bkk_rise_early"] = k.get("T4_bangkok_city_to_khwaeng_early_bvol_median_APE_chg")
        k["T4_bvol_bkk_rise_2024"] = k.get("T4_bangkok_city_to_khwaeng_2024_bvol_median_APE_chg")
        imp = C.get("importance_2024", {})
        for name in ("base", "ntl", "bvol"):
            if name in imp:
                k[f"T4_oob_2024_{name}"] = imp[name]["oob_r2"]

    # Access (step 6; two decimals stored)
    for layer, row in acc.iterrows():
        k[f"acc_{layer}"] = row.within_2km_pct
        k[f"pop_{layer}_m"] = row["pop"] / 1e6
    k["acc_units"] = int(acc.units.iloc[0])
    k["acc_gap_total"] = k["acc_worldpop_2020"] - k["acc_gridpop_resident_2025"]
    k["acc_gap_province"] = k["acc_worldpop_2020"] - k["acc_worldpop_2020_at_census_province_totals"]
    k["acc_gap_placement"] = k["acc_worldpop_2020_at_census_province_totals"] - k["acc_gridpop_resident_2025"]
    k["acc_gap_placement_wp2025"] = k["acc_worldpop_2025_at_census_province_totals"] - k["acc_gridpop_resident_2025"]
    return k


# (section, what, cited, key, decimals, scale, source, note); key None = external or text
P = "output/validation/"
# V3b-d: rounded JSON in v1 and v2; the unrounded tambon table step 9 writes since v3
HX = "holdout_extra.json (v1, v2) / holdout_extra_tambon.csv (v3)"
ROWS = [
    ("Abstract", "mean provincial error, NHSO registry (%)", "about 9", "V1_nhso_MAPE", 0, 1, P + "province_2024.csv", ""),
    ("Abstract", "mean provincial error, house register (%)", "about 9", "V1_dopa_MAPE", 0, 1, P + "province_2024.csv", ""),
    ("Abstract", "mean provincial error, WorldPop (%)", "19", "V1_worldpop_MAPE", 0, 1, P + "province_2024.csv", ""),
    ("Abstract", "registers miss a quarter or more of metro residents: registry short (%)", "a quarter or more", "bmr_nhso_pct", 1, -1, P + "province_2024.csv", ""),
    ("Abstract", "WorldPop overstates metro residents by two-fifths (%)", "two-fifths", "bmr_worldpop_pct", 1, 1, P + "province_2024.csv", ""),
    ("Abstract", "district to tambon median error, forest (%)", "10", "V3_rf_per_building_province_cv_median_APE", 0, 1, P + "v3_tambon_<early>.csv", ""),
    ("Abstract", "census-adjusted layer minus registry (million)", "3.2", "gap_total_m", 1, 1, "output/08_summary.json", ""),
    ("Abstract", "within 2 km, census-adjusted layer (%)", "64", "acc_gridpop_resident_2025", 0, 1, P + "access.csv", ""),
    ("Abstract", "within 2 km, WorldPop 2020 (%)", "71", "acc_worldpop_2020", 0, 1, P + "access.csv", ""),
    ("1", "latent population, NSO survey (million; %)", "8.6; 12.2", None, None, None, "external: NSO 2026b", ""),
    ("1", "census Table 5: other province, other country, no register, unknown (million)", "0.85; 2.41; 0.22; 1.68", None, None, None, "external: NSO 2026a Table 5", ""),
    ("1", "survey: registered abroad; other province (million); eightfold", "2.01; 6.50; eightfold", None, None, None, "external: NSO 2026b", ""),
    ("1", "UCS members outside home province Dec 2024, all and Bangkok (%)", "13.6; 24.6", None, None, None, "external: NHSO n.d.-c (Dec 2024, unchanged)", ""),
    ("1", "provinces D registry vs house register, 2024 (%)", "1.4", "D_nhso_dopa_province_2024", 1, 1, P + "tambon_2024.csv", ""),
    ("1", "mean provincial error, both registers (%)", "8.8", "V1_nhso_MAPE", 1, 1, P + "province_2024.csv", "house register 8.82 also rounds to 8.8"),
    ("1", "WorldPop mean provincial error (%)", "19.2", "V1_worldpop_MAPE", 1, 1, P + "province_2024.csv", ""),
    ("1", "within 2 km, census-adjusted / national map layer (%)", "64; 71", "acc_gridpop_resident_2025", 0, 1, P + "access.csv", "71 = WorldPop 2020, unchanged"),
    ("2.1", "foreigners in house register end 2022 / total", "983,994; 66,090,475", None, None, None, "external: Central Registration Office 2023", ""),
    ("2.1", "latent population in municipal areas / Bangkok (%)", "72.9; 32.9", None, None, None, "external: NSO 2026b", ""),
    ("2.2", "UCS members (million), share of registry (%)", "46.9; 70", None, None, None, "external: NHSO n.d.-c; Dec 2024 NHSO input identical in v2", ""),
    ("2.2", "UCS members that can be placed, Dec 2024 (million)", "46.8", "uc_placed_2024_m", 1, 1, "output/04_summary_2024.json", ""),
    ("2.2", "unit changes FY2020, share across provinces (%)", "1,964,059; 56", None, None, None, "external: NHSO n.d.-d", ""),
    ("2.2", "members moved by NHSO in Bangkok, 2026", "26,262", None, None, None, "external: Krungthep Turakij 2026", ""),
    ("2.3", "post-enumeration survey EAs; census total; Thai nationals; non-Thai (million); Myanmar (million)", "720; 70,275,751; 64,566,896; 5.71; 3.87", None, None, None, "external: NSO 2026a, 2026c", ""),
    ("2.3", "census minus house register end 2024 (million)", "4.3", "census_minus_dopa_m", 1, 1, "census CSV; data/interim/dopa_tambon.parquet", ""),
    ("2.3", "WorldPop R2025A districts", "928", None, None, None, "external: WorldPop 2025b", ""),
    ("3.1", "registry snapshot months", "June 2020 and December 2024", None, None, None, "text", "v3: December 2019 and December 2024 (v2: December 2020)"),
    ("3.1", "registry total, early snapshot (Jun 2020 / Dec 2020 / Dec 2019)", "67,156,107", "reg_total_early", 0, 1, "output/04_summary_<early>.json", "not checked against NHSO report 03 for Dec 2019 (no downloads)"),
    ("3.1", "registry total, Dec 2024", "67,146,583", "reg_total_2024", 0, 1, "output/04_summary_2024.json", ""),
    ("3.1", "house register total, early year (31 Dec 2020 / 2020 / 2019)", "66,186,727", "dopa_total_early", 0, 1, "data/interim/dopa_tambon.parquet", ""),
    ("3.1", "house register date of the early year", "31 December 2020", None, None, None, "text", "v3: 31 December 2019 (31 Dec 2562)"),
    ("3.1", "house register total, 31 Dec 2024", "65,951,210", "dopa_total_2024", 0, 1, "data/interim/dopa_tambon.parquet", ""),
    ("3.1", "facility registry date", "September 2025", None, None, None, "text", "v2: 20 November 2026 (PC-Map, Zenodo 10.5281/zenodo.24533162)"),
    ("3.1", "tambon codes in the boundary layer", "7,429", "tambon_codes", 0, 1, "data/interim/01_summary.json", ""),
    ("3.1", "house-register tambon codes matched (%)", "99.9", "tambon_match_pct", 1, 1, "data/interim/dopa_tambon.parquet", ""),
    ("3.2", "settled cells", "9,629,599", "settled_cells", 0, 1, "data/interim/01_summary.json", ""),
    ("3.2", "settled cells without a DUC share (%)", "0.26", None, None, None, "data/interim/02_log.txt (step 2 not rerun)", "unchanged"),
    ("3.3", "districts without a unit, early year", "three", "districts_without_unit_early", 0, 1, "data/interim/zones.parquet", ""),
    ("3.3", "districts without a unit, 2024", "two", "districts_without_unit_2024", 0, 1, "data/interim/zones.parquet", ""),
    ("3.3", "control zones, early year", "876", "zones_early", 0, 1, "output/04_summary_<early>.json", ""),
    ("3.3", "control zones, 2024", "877", "zones_2024", 0, 1, "output/04_summary_2024.json", ""),
    ("3.3", "other rights, Dec 2024 (million)", "19.6", "other_placed_2024_m", 1, 1, "output/04_summary_2024.json", ""),
    ("3.3", "other rights, share of placed (%)", "29", "other_share_2024", 0, 1, "output/04_summary_2024.json", ""),
    ("3.3", "Nong Khai and Bueng Kan form one unit", "one unit", None, None, None, "text", "v2: merge dropped (Percy, 25 Nov); each province is its own unit"),
    ("3.3", "UCS registrants at the Bueng Kan hospital with Nong Khai's code, 2024", "48,288", "bueng_kan_unit_2024", 0, 1, "data/interim/nhso_units.parquet", "UCS, WEL and STP at unit 11043 (district 3803), registry code 43"),
    ("3.3", "unplaced registrants, early year", "63,842", "unplaced_early", 0, 1, "data/interim/01_summary.json", ""),
    ("3.3", "unplaced registrants, 2024", "60,023", "unplaced_2024", 0, 1, "data/interim/01_summary.json", ""),
    ("3.3", "unplaced share, 2024 (%)", "0.09", "unplaced_pct_2024", 2, 1, "data/interim/01_summary.json", ""),
    ("3.3", "unplaced share, early year (%)", "0.09", "unplaced_pct_early", 2, 1, "data/interim/01_summary.json", "draft's 'about 0.09%' fits 2024; June 2020 was 0.095%"),
    ("3.4", "tambons trained", "7,424", "tambons_trained", 0, 1, "data/interim/rf_2024.json", "step 3 not rerun: its inputs are unchanged"),
    ("3.4", "out-of-bag R2, Dec 2024", "0.44", "oob_r2_2024", 2, 1, "data/interim/rf_2024.json", ""),
    ("3.4", "R2 with provinces held out, Dec 2024", "0.33", "cv_r2_2024", 2, 1, "data/interim/rf_2024.json", ""),
    ("3.5", "house-register municipal office share (%)", "34.3", "dopa_municipal_share", 1, 1, "output/08_summary.json", ""),
    ("3.5", "census municipal share (%)", "50.8", "census_municipal_share", 1, 1, "output/08_summary.json", ""),
    ("4.1", "registry minus house register, 2024 (million)", "1.2", "reg_minus_dopa_2024_m", 1, 1, "04 summary; dopa_tambon", ""),
    ("4.1", "registry and house register, Dec 2024 (million)", "67.15; 65.95", "reg_total_2024", 2, 1e-6, "output/04_summary_2024.json", "house register 65.95 unchanged"),
    ("4.1", "STP, foreigners with DOPA numbers, not at address (2024)", "714,095; 358,923; 76,695", None, None, None, "external: NHSO n.d.-c; Dec 2024 input identical", ""),
    ("4.1", "provinces D registry vs house register, 2024 (%)", "1.4", "D_nhso_dopa_province_2024", 1, 1, P + "tambon_2024.csv", ""),
    ("4.1", "districts D registry vs house register, 2024 (%)", "3.3", "D_nhso_dopa_district_2024", 1, 1, P + "tambon_2024.csv", ""),
    ("4.1", "provinces D, early snapshot (%)", "1.3 (June 2020)", "D_nhso_dopa_province_early", 1, 1, P + "tambon_<early>.csv", ""),
    ("4.1", "Bangkok, registry (million)", "5.99", "bkk_nhso_m", 2, 1, P + "province_2024.csv", ""),
    ("4.1", "Bangkok, house register (million)", "5.46", "bkk_dopa_m", 2, 1, P + "province_2024.csv", ""),
    ("4.1", "Bangkok, registry above house register (%)", "9.8", "bkk_nhso_vs_dopa_pct", 1, 1, P + "province_2024.csv", ""),
    ("4.1", "UCS and STP per house-register person, national 2024", "0.72", "V2_national_ratio_2024", 2, 1, P + "zones_2024.csv", ""),
    ("4.1", "zone ratio p10, 2024", "0.65", "V2_p10_2024", 2, 1, P + "zones_2024.csv", ""),
    ("4.1", "zone ratio p90, 2024", "0.83", "V2_p90_2024", 2, 1, P + "zones_2024.csv", "draft slip: summary.json stores 0.825, unrounded 0.8246"),
    ("4.1", "zones more than 10% off their province, 2024 (%)", "17.9", "V2_share_zones_off_2024", 1, 1, P + "zones_2024.csv", ""),
    ("4.1", "house-register population in those zones, 2024 (%)", "17.8", "V2_dopa_share_off_2024", 1, 1, P + "zones_2024.csv", "draft slip: summary.json stores 17.75, unrounded 17.7465"),
    ("4.1", "zones more than 10% off, early year (%)", "17.1", "V2_share_zones_off_early", 1, 1, P + "zones_<early>.csv", ""),
    ("4.1", "zones more than 10% above their province, 2024", "76", "V2_zones_above_2024", 0, 1, P + "zones_2024.csv", ""),
    ("4.1", "of them containing the provincial capital (district PP01)", "13", "V2_above_capital_2024", 0, 1, "zones_2024.csv; zones.parquet", ""),
    ("4.1", "zones more than 10% below, 2024", "81", "V2_zones_below_2024", 0, 1, P + "zones_2024.csv", ""),
    ("4.1", "of them containing the provincial capital", "one", "V2_below_capital_2024", 0, 1, "zones_2024.csv; zones.parquet", ""),
    ("4.2", "mean absolute error: registry (%)", "8.8", "V1_nhso_MAPE", 1, 1, P + "province_2024.csv", ""),
    ("4.2", "mean absolute error: house register (%)", "8.8", "V1_dopa_MAPE", 1, 1, P + "province_2024.csv", ""),
    ("4.2", "mean absolute error: WorldPop 2025 (%)", "19.2", "V1_worldpop_MAPE", 1, 1, P + "province_2024.csv", ""),
    ("4.2", "provinces off by more than 25%: registry (%)", "9.1", "V1_nhso_share_over_25", 1, 1, P + "province_2024.csv", ""),
    ("4.2", "provinces off by more than 25%: house register (%)", "7.8", "V1_dopa_share_over_25", 1, 1, P + "province_2024.csv", ""),
    ("4.2", "D against census: registry (%)", "6.9", "V1_nhso_D", 1, 1, P + "province_2024.csv", ""),
    ("4.2", "D against census: house register (%)", "7.1", "V1_dopa_D", 1, 1, P + "province_2024.csv", ""),
    ("4.2", "D against census: WorldPop (%)", "10.2", "V1_worldpop_D", 1, 1, P + "province_2024.csv", ""),
    ("4.2", "RMSE (% of mean): WorldPop", "40.6", "V1_worldpop_pct_RMSE", 1, 1, P + "province_2024.csv", ""),
    ("4.2", "RMSE (% of mean): registry", "39.1", "V1_nhso_pct_RMSE", 1, 1, P + "province_2024.csv", ""),
    ("4.2", "RMSE (% of mean): house register", "45.2", "V1_dopa_pct_RMSE", 1, 1, P + "province_2024.csv", ""),
    ("4.2", "census, Bangkok (million)", "8.91", "bkk_census_m", 2, 1, "census CSV", ""),
    ("4.2", "Bangkok: registry vs census (%)", "32.8 fewer", "bkk_nhso_pct", 1, -1, P + "province_2024.csv", ""),
    ("4.2", "Bangkok: house register vs census (%)", "38.8 fewer", "bkk_dopa_pct", 1, -1, P + "province_2024.csv", ""),
    ("4.2", "Bangkok: WorldPop vs census (%)", "24.8 more", "bkk_worldpop_pct", 1, 1, P + "province_2024.csv", ""),
    ("4.2", "metro region: census (million)", "15.27", "bmr_census_m", 2, 1, "census CSV", ""),
    ("4.2", "metro region: registry (million)", "11.32", "bmr_nhso_m", 2, 1, P + "province_2024.csv", ""),
    ("4.2", "metro region: registry vs census (%)", "25.8 fewer", "bmr_nhso_pct", 1, -1, P + "province_2024.csv", ""),
    ("4.2", "metro region: house register (million)", "10.91", "bmr_dopa_m", 2, 1, P + "province_2024.csv", ""),
    ("4.2", "metro region: house register vs census (%)", "28.6 fewer", "bmr_dopa_pct", 1, -1, P + "province_2024.csv", ""),
    ("4.2", "metro region: WorldPop (million)", "21.30", "bmr_worldpop_m", 2, 1, P + "province_2024.csv", ""),
    ("4.2", "share of the metro gap closed by the registry (%)", "about a tenth", "bmr_gap_closed_pct", 1, 1, P + "province_2024.csv", ""),
    ("4.2", "share of the Bangkok gap closed (%)", "about 15", "bkk_gap_closed_pct", 1, 1, P + "province_2024.csv", ""),
    ("4.2", "Chon Buri, registry vs census (%)", "29 fewer", "chonburi_nhso_pct", 0, -1, P + "province_2024.csv", ""),
    ("4.2", "Ranong, registry vs census (%)", "22 fewer", "ranong_nhso_pct", 0, -1, P + "province_2024.csv", ""),
    ("4.2", "Phuket, registry vs census (%)", "18 fewer", "phuket_nhso_pct", 0, -1, P + "province_2024.csv", ""),
    ("4.2", "Phuket, WorldPop vs census (%)", "96 more", "phuket_worldpop_pct", 0, 1, P + "province_2024.csv", ""),
    ("4.2", "Lamphun, registry vs census (%)", "about 36 fewer", "lamphun_nhso_pct", 0, -1, P + "province_2024.csv", ""),
    ("4.2", "Lamphun, house register vs census (%)", "about 36 fewer", "lamphun_dopa_pct", 0, -1, P + "province_2024.csv", ""),
    ("4.2", "Lamphun, WorldPop vs census (%)", "about 36 fewer", "lamphun_worldpop_pct", 0, -1, P + "province_2024.csv", ""),
    ("4.2", "Lamphun collective households / residents", "8,387; 621,765", None, None, None, "external: NSO 2026a Table 1", ""),
    ("4.2", "Northeast: registry above census, largest (%)", "26 (upper end of 10 to 26)", "ne_nhso_max", 0, 1, P + "province_2024.csv", "provinces 30-49; the draft's 26 is the house register's maximum (next row but one), the registry's is 25"),
    ("4.2", "Northeast: registry vs census, smallest (%)", "10 (lower end, 'much of the Northeast')", "ne_nhso_min", 0, 1, P + "province_2024.csv", "the 10 is not the minimum over provinces 30-49; how the draft chose it is not recorded"),
    ("4.2", "Northeast: house register above census, largest (%)", "26", "ne_dopa_max", 0, 1, P + "province_2024.csv", ""),
    ("4.2", "Northeast: WorldPop below census, range (%)", "45 (upper end of 15 to 45)", "ne_worldpop_min", 0, -1, P + "province_2024.csv", "largest shortfall over provinces 30-49"),
    ("4.2", "Northeast: WorldPop below census, smallest shortfall (%)", "15 (lower end)", "ne_worldpop_max", 0, -1, P + "province_2024.csv", "provinces 30-49: one Northeast province has WorldPop above the census, so 15 is not an extreme; how the draft chose it is not recorded"),
    ("4.3", "district to tambon: forest median error (%)", "9.9", "V3_rf_per_building_province_cv_median_APE", 1, 1, P + "v3_tambon_<early>.csv", ""),
    ("4.3", "tambons in the test", "7,424", "V3_n", 0, 1, P + "v3_tambon_<early>.csv", ""),
    ("4.3", "forest RMSE (% of mean)", "26.5", "V3_rf_per_building_province_cv_pct_RMSE", 1, 1, P + "v3_tambon_<early>.csv", ""),
    ("4.3", "forest variance explained (%)", "93.4", "V3_rf_per_building_province_cv_R2", 1, 100, P + "v3_tambon_<early>.csv", ""),
    ("4.3", "building counts: median error (%)", "10.7", "V3_building_count_median_APE", 1, 1, P + "v3_tambon_<early>.csv", ""),
    ("4.3", "building counts: RMSE (%)", "32.5", "V3_building_count_pct_RMSE", 1, 1, P + "v3_tambon_<early>.csv", ""),
    ("4.3", "forest cut RMSE by (%)", "about a fifth", "V3_fifth", 1, 1, P + "v3_tambon_<early>.csv", ""),
    ("4.3", "total area: median error (%)", "30.0", "V3_areal_median_APE", 1, 1, P + "v3_tambon_<early>.csv", ""),
    ("4.3", "WorldPop 2020 rescaled: median error (%)", "27.9", "V3_worldpop_2020_median_APE", 1, 1, P + "v3_tambon_<early>.csv", ""),
    ("4.3", "province to tambon: forest / buildings / WorldPop median error (%)", "12.7", "V3b_rf_per_building_province_cv_median_APE", 1, 1, P + HX, "v1 and v2: two decimals stored; v3: unrounded"),
    ("4.3", "province to tambon: building counts median error (%)", "14.6", "V3b_building_count_median_APE", 1, 1, P + HX, ""),
    ("4.3", "province to tambon: WorldPop 2020 median error (%)", "29.4", "V3b_worldpop_median_APE", 1, 1, P + HX, ""),
    ("4.3", "Bangkok to khwaeng: forest median error (%)", "19.0", "V3c_rf_per_building_province_cv_median_APE", 1, 1, P + HX, ""),
    ("4.3", "Bangkok to khwaeng: building counts (%)", "23.2", "V3c_building_count_median_APE", 1, 1, P + HX, ""),
    ("4.3", "Bangkok to khwaeng: WorldPop 2020 (%)", "24.9", "V3c_worldpop_median_APE", 1, 1, P + HX, ""),
    ("4.3", "district to tambon 2024: forest (%)", "9.7", "V3d_rf_per_building_province_cv_median_APE", 1, 1, P + HX, ""),
    ("4.3", "district to tambon 2024: WorldPop R2025A (%)", "13.1", "V3d_worldpop_median_APE", 1, 1, P + HX, ""),
    ("4.3", "district to tambon 2024: building counts (%)", "10.6", "V3d_building_count_median_APE", 1, 1, P + HX, ""),
    ("4.3 / Table 4", "night-time lights and built-up volume test: every figure", "0.02-0.21; 12.90->12.68; under 2%; 0.02-0.36; 0.15; 0.34; 0.39; 0.43->0.46; Table 4", None, None, None, P + "covariate_test.json", "step 10 not rerun (its inputs are unchanged); unchanged"),
    ("4.4", "1 km log correlation, registry vs WorldPop 2025", "0.95", "corr_nhso_wp_1km_2024", 2, 1, P + "summary.json", ""),
    ("4.4", "1 km log correlation, early registry vs WorldPop 2020", "0.71", "corr_nhso_wp_1km_early", 2, 1, P + "summary.json", "WorldPop 2020 stays the comparison for 2019"),
    ("4.4", "D registry vs WorldPop 2025: provinces (%)", "16.0", "D_nhso_wp_province_2024", 1, 1, P + "tambon_2024.csv", ""),
    ("4.4", "D registry vs WorldPop 2025: districts (%)", "18.4", "D_nhso_wp_district_2024", 1, 1, P + "tambon_2024.csv", ""),
    ("4.4", "D registry vs WorldPop 2025: 1 km (%)", "22.5", "D_nhso_wp_1km_2024", 1, 1, P + "summary.json", "four decimals stored"),
    ("4.4", "D census-adjusted vs WorldPop 2025: provinces (%)", "10.2", "D_resident_wp_province", 1, 1, P + "province_2024.csv", "unrounded; 08_summary stores 0.1025"),
    ("4.4", "D census-adjusted vs WorldPop 2025: districts (%)", "14.4", "D_resident_wp_district", 1, 1, "output/08_summary.json", ""),
    ("4.4", "D census-adjusted vs WorldPop 2025: 1 km (%)", "19.4", "D_resident_wp_1km", 1, 1, "output/08_summary.json", ""),
    ("4.5", "census-adjusted layer (million)", "70.28", "resident_total_m", 2, 1, "output/08_summary.json", ""),
    ("4.5", "more than the registry layer (million)", "3.19", "gap_total_m", 2, 1, "output/08_summary.json", ""),
    ("4.5", "provinces with a factor above 1", "30", "provinces_factor_above_1", 0, 1, P + "resident_factors.csv", ""),
    ("4.5", "residents above registrants there (million)", "5.91", "surplus_m", 2, 1, P + "resident_factors.csv", ""),
    ("4.5", "other provinces", "47", "provinces_factor_below_1", 0, 1, P + "resident_factors.csv", ""),
    ("4.5", "registrants above residents there (million)", "2.72", "deficit_m", 2, 1, P + "resident_factors.csv", ""),
    ("4.5", "Bangkok's surplus (million)", "2.92", "bkk_surplus_m", 2, 1, P + "resident_factors.csv", ""),
    ("4.5", "Bangkok's share of the surplus (%)", "49", "bkk_surplus_share", 0, 1, P + "resident_factors.csv", ""),
    ("4.5", "metro region's share of the surplus (%)", "67", "bmr_surplus_share", 0, 1, P + "resident_factors.csv", ""),
    ("4.5", "metro region with Chon Buri, Rayong, Chachoengsao (%)", "82", "bmr_east_surplus_share", 0, 1, P + "resident_factors.csv", ""),
    ("4.5", "smallest factor (Tak)", "0.79", "factor_min", 2, 1, P + "resident_factors.csv", ""),
    ("4.5", "largest factor (Lamphun)", "1.57", "factor_max", 2, 1, P + "resident_factors.csv", ""),
    ("4.5", "Bangkok's factor", "1.49", "factor_bkk", 2, 1, P + "resident_factors.csv", ""),
    ("4.5", "largest deficits", "Buri Ram; Ubon Ratchathani; Roi Et; Maha Sarakham; Tak", "largest_deficits", None, None, P + "resident_factors.csv", ""),
    ("4.5", "census above house register (million)", "4.32", "census_minus_dopa_m", 2, 1, "census CSV; dopa_tambon", ""),
    ("4.5", "non-Thai in census; about 4.7 million more than ~1 million; Thai 64.57 million, 0.4 million fewer", "5.71; 4.7; 64.57; 0.4", None, None, None, "external: NSO 2026a Table 4; CRO 2023", ""),
    ("4.5", "bracket of people living away: 0.85, 1.68, 2.5, 6.50 million; Chiang Mai 0.3 million; Bangkok 1.4 million non-Thai", "0.85; 1.68; 2.5; 6.50; 0.3; 1.4", None, None, None, "external: NSO 2026a, 2026b", ""),
    ("4.5", "deficit of losing provinces, net (million)", "about 2.7", "deficit_m", 1, 1, P + "resident_factors.csv", ""),
    ("4.6 / Table 5", "within 2 km: WorldPop 2020 (%)", "70.8", "acc_worldpop_2020", 1, 1, P + "access.csv", "two decimals stored"),
    ("4.6 / Table 5", "within 2 km: census-adjusted layer (%)", "64.0", "acc_gridpop_resident_2025", 1, 1, P + "access.csv", ""),
    ("4.6 / Table 5", "within 2 km: registry layer (%)", "62.1", "acc_gridpop_all_2024", 1, 1, P + "access.csv", ""),
    ("4.6 / Table 5", "within 2 km: UCS layer (%)", "61.3", "acc_gridpop_uc_2024", 1, 1, P + "access.csv", ""),
    ("4.6 / Table 5", "within 2 km: WorldPop 2025 (%)", "69.7", "acc_worldpop_2025", 1, 1, P + "access.csv", ""),
    ("4.6 / Table 5", "within 2 km: WorldPop 2020 at census totals (%)", "69.0", "acc_worldpop_2020_at_census_province_totals", 1, 1, P + "access.csv", ""),
    ("4.6 / Table 5", "within 2 km: WorldPop 2025 at census totals (%)", "67.1", "acc_worldpop_2025_at_census_province_totals", 1, 1, P + "access.csv", ""),
    ("4.6 / Table 5", "within 2 km: building counts at census totals (%)", "63.1", "acc_building_count_at_census_province_totals", 1, 1, P + "access.csv", ""),
    ("4.6", "gap WorldPop 2020 to census-adjusted (points)", "6.8", "acc_gap_total", 1, 1, P + "access.csv", ""),
    ("4.6", "province-totals part (points)", "about 2", "acc_gap_province", 1, 1, P + "access.csv", ""),
    ("4.6", "placement part (points)", "4.9", "acc_gap_placement", 1, 1, P + "access.csv", ""),
    ("4.6", "placement part, WorldPop 2025 (points)", "3.1", "acc_gap_placement_wp2025", 1, 1, P + "access.csv", ""),
    ("Table 5", "people: WorldPop 2020 (million)", "69.80", "pop_worldpop_2020_m", 2, 1, P + "access.csv", ""),
    ("Table 5", "people: census totals layers (million)", "70.28", "pop_gridpop_resident_2025_m", 2, 1, P + "access.csv", ""),
    ("Table 5", "people: WorldPop 2025 (million)", "71.65", "pop_worldpop_2025_m", 2, 1, P + "access.csv", ""),
    ("Table 5", "people: registry layer (million)", "67.09", "pop_gridpop_all_2024_m", 2, 1, P + "access.csv", ""),
    ("Table 5", "people: UCS layer (million)", "46.80", "pop_gridpop_uc_2024_m", 2, 1, P + "access.csv", ""),
    ("Table 5", "class P units with coordinates", "11,804", "acc_units", 0, 1, P + "access.csv", "of 11,805 (facility list of PC-Map, unchanged)"),
    ("5.1", "insured employees; home-province rights, Dec 2024 (million)", "12.8; 6.8", None, None, None, "NHSO Dec 2024 input (identical in v2); grouping not in the pipeline", "unchanged"),
    ("5.1", "UCS members outside home province (million; %)", "6.35; 13.6", None, None, None, "external: NHSO n.d.-c", ""),
    ("5.1", "provinces D, net, 2024 (%)", "1.4", "D_nhso_dopa_province_2024", 1, 1, P + "tambon_2024.csv", ""),
    ("5.1", "barely moved between June 2020 and December 2024", "June 2020 1.3 vs Dec 2024 1.4", "D_nhso_dopa_province_early", 1, 1, P + "tambon_<early>.csv", "v3: December 2019 against December 2024 (1.4)"),
    ("5.1", "Bangkok census minus house register (million)", "3.45", "bkk_census_minus_dopa_m", 2, 1, P + "province_2024.csv", ""),
    ("5.1", "Bangkok UCS members from other provinces", "875,562", None, None, None, "external: NHSO n.d.-c", ""),
    ("5.2", "gap part one, 0.85 to 6.5 million; 4.7 million; 87%; 82% working age", "0.85; 6.5; 4.7; 87; 82", None, None, None, "external: NSO 2026a, 2026b", ""),
    ("5.2", "more than four-fifths of the surplus in metro and eastern seaboard (%)", "more than four-fifths", "bmr_east_surplus_share", 0, 1, P + "resident_factors.csv", ""),
    ("5.3", "WorldPop: metro region above census (%)", "40 more", "bmr_worldpop_pct", 0, 1, P + "province_2024.csv", ""),
    ("5.3", "WorldPop: Northeast up to (%) fewer", "45", "ne_worldpop_min", 0, -1, P + "province_2024.csv", ""),
    ("5.3", "Stevens et al. RMSE, Cambodia and Vietnam (%)", "38.8; 62.0", None, None, None, "external: Stevens et al. 2015", ""),
    ("5.4", "limitation 8: no measure of uncertainty", "no intervals", None, None, None, "text", "v2: step 11 gives tambon intervals and 95% intervals for the 2 km shares (uncertainty.json)"),
    ("5.4", "registrants without a province (2024)", "about 60,000", "unplaced_2024", 0, 1, "data/interim/01_summary.json", ""),
    ("Table 1", "registry reference date", "Dec 2024 (and Jun 2020)", None, None, None, "text", "v3: Dec 2024 (and Dec 2019); house register 31 Dec 2024 (and 31 Dec 2019)"),
    ("Table 1", "WorldPop R2025A / 2020 totals", "71,646,814; 69,799,978", None, None, None, P + "summary.json", "unchanged"),
    ("Table 2", "totals: registry (million)", "67.09", "V1_nhso_total_m", 2, 1, P + "province_2024.csv", ""),
    ("Table 2", "totals: house register (million)", "65.95", "V1_dopa_total_m", 2, 1, P + "province_2024.csv", ""),
    ("Table 2", "totals: WorldPop within tambons (million)", "71.63", "V1_worldpop_total_m", 2, 1, P + "province_2024.csv", ""),
    ("Table 2", "totals: census (million)", "70.28", "census_total_m", 2, 1, "census CSV", ""),
    ("Table 2", "median absolute error: registry / house register / WorldPop (%)", "5.8", "V1_nhso_median_APE", 1, 1, P + "province_2024.csv", ""),
    ("Table 2", "median absolute error: house register (%)", "6.0", "V1_dopa_median_APE", 1, 1, P + "province_2024.csv", ""),
    ("Table 2", "median absolute error: WorldPop (%)", "15.0", "V1_worldpop_median_APE", 1, 1, P + "province_2024.csv", ""),
    ("Table 2", "provinces off by more than 25%: WorldPop (%)", "22.1", "V1_worldpop_share_over_25", 1, 1, P + "province_2024.csv", ""),
    ("Table 2", "R2: registry", "0.88", "V1_nhso_R2", 2, 1, P + "province_2024.csv", ""),
    ("Table 2", "R2: house register", "0.84", "V1_dopa_R2", 2, 1, P + "province_2024.csv", ""),
    ("Table 2", "R2: WorldPop", "0.87", "V1_worldpop_R2", 2, 1, P + "province_2024.csv", ""),
    ("Table 2 notes", "mean absolute error, registry (%)", "8.78", "V1_nhso_MAPE", 2, 1, P + "province_2024.csv", ""),
    ("Table 2 notes", "mean absolute error, house register (%)", "8.82", "V1_dopa_MAPE", 2, 1, P + "province_2024.csv", ""),
]
# Table 3 rows: median error, RMSE, R2, D for each weighting
T3 = [("A", "V3", m, lab, vals) for m, lab, vals in [
    ("areal", "Total area", "30.0; 85.7; 0.30; 21.7"), ("settled_area", "Settled area", "17.6; 57.0; 0.69; 13.0"),
    ("worldpop_2020", "WorldPop 2020, rescaled", "27.9; 48.9; 0.77; 15.3"), ("building_area", "Footprint area", "12.5; 35.0; 0.88; 8.4"),
    ("building_count", "Building count", "10.7; 32.5; 0.90; 7.4"), ("rf_density_province_cv", "Forest, per settled km2", "10.3; 26.9; 0.93; 6.6"),
    ("rf_per_area_province_cv", "Forest, per m2 of footprint", "10.0; 27.0; 0.93; 6.6"),
    ("rf_per_building_province_cv", "Forest, per building", "9.9; 26.5; 0.93; 6.4")]] + \
    [("B", "V3b", m, lab, vals) for m, lab, vals in [("worldpop", "WorldPop 2020, rescaled", "29.4; 54.7; 0.72; 16.4"),
                                                     ("building_count", "Building count", "14.6; 40.0; 0.85; 9.6"),
                                                     ("rf_per_building_province_cv", "Forest, per building", "12.7; 33.3; 0.90; 8.3")]] + \
    [("C", "V3c", m, lab, vals) for m, lab, vals in [("worldpop", "WorldPop 2020, rescaled", "24.9; 41.1; 0.74; 14.0"),
                                                     ("building_count", "Building count", "23.2; 33.3; 0.83; 11.1"),
                                                     ("rf_per_building_province_cv", "Forest, per building", "19.0; 27.7; 0.88; 9.4")]] + \
    [("D", "V3d", m, lab, vals) for m, lab, vals in [("worldpop", "WorldPop R2025A 2025, rescaled", "13.1; 34.7; 0.89; 8.7"),
                                                     ("building_count", "Building count", "10.6; 30.2; 0.91; 7.1"),
                                                     ("rf_per_building_province_cv", "Forest, per building", "9.7; 25.7; 0.94; 6.3")]]
# Ties in holdout_extra.json settled by recomputing step 9's forest unrounded (26 Nov 2026;
# step 9's output is identical in v1 and v2)
TIE_NOTES = {"V3b_rf_per_building_province_cv_pct_RMSE": "JSON stores 33.25; unrounded 33.2517 (used here), so the draft's 33.3 is right"}
# key: (value stored in the JSON, unrounded value); used only while the JSON still holds the stored value
UNROUNDED = {"V3b_rf_per_building_province_cv_pct_RMSE": (33.25, 33.2517)}
for panel, pre, m, lab, vals in T3:
    src = P + ("v3_tambon_<early>.csv" if pre == "V3" else HX)
    for sc, cited, dec in zip(["median_APE", "pct_RMSE", "R2", "D"], vals.split("; "), [1, 1, 2, 1]):
        key = f"{pre}_{m}_{sc}"
        ROWS.append((f"Table 3 {panel}", f"{lab}: {sc}", cited, key, dec, 1, src, TIE_NOTES.get(key, "")))
ROWS += [
    ("Table 3 notes", "forest R2 with provinces held out, early year", "0.35", "cv_r2_early", 2, 1, "data/interim/rf_<early>.json", ""),
    ("Table 3 notes", "tambons in the early-year tests", "7,424", "V3_n", 0, 1, P + "v3_tambon_<early>.csv", ""),
    ("Table 3 notes", "forest R2 with provinces held out, 2024", "0.33", "cv_r2_2024", 2, 1, "data/interim/rf_2024.json", ""),
    ("Table 3 notes", "Bangkok khwaeng in the test", "168", "V3c_n", 0, 1, P + HX, ""),
    ("4.2 rule", "Northeast: provinces with the registry 10% or more above the census", "(new)", "ne_nhso_n_rule", 0, 1, P + "province_2024.csv", "rule that reproduces the draft's ranges; provinces 30-49"),
    ("4.2 rule", "Northeast: registry excess in those provinces, lowest (%)", "10", "ne_nhso_lo_rule", 0, 1, P + "province_2024.csv", ""),
    ("4.2 rule", "Northeast: registry excess in those provinces, highest (%)", "26", "ne_nhso_hi_rule", 0, 1, P + "province_2024.csv", "the draft's 26 is the house register's"),
    ("4.2 rule", "Northeast: provinces with the house register 10% or more above", "(new)", "ne_dopa_n_rule", 0, 1, P + "province_2024.csv", ""),
    ("4.2 rule", "Northeast: house-register excess there, lowest (%)", "10", "ne_dopa_lo_rule", 0, 1, P + "province_2024.csv", ""),
    ("4.2 rule", "Northeast: house-register excess there, highest (%)", "26", "ne_dopa_hi_rule", 0, 1, P + "province_2024.csv", ""),
    ("4.2 rule", "Northeast: provinces with WorldPop 15% or more below", "(new)", "ne_worldpop_n_rule", 0, 1, P + "province_2024.csv", ""),
    ("4.2 rule", "Northeast: WorldPop shortfall there, smallest (%)", "15", "ne_worldpop_lo_rule", 0, 1, P + "province_2024.csv", ""),
    ("4.2 rule", "Northeast: WorldPop shortfall there, largest (%)", "45", "ne_worldpop_hi_rule", 0, 1, P + "province_2024.csv", ""),
    ("4.2 rule", "Northeast: median over 20 provinces, registry vs census (%)", "(new)", "ne_nhso_median", 1, 1, P + "province_2024.csv", ""),
    ("4.2 rule", "Northeast: median, house register vs census (%)", "(new)", "ne_dopa_median", 1, 1, P + "province_2024.csv", ""),
    ("4.2 rule", "Northeast: median, WorldPop vs census (%)", "(new)", "ne_worldpop_median", 1, 1, P + "province_2024.csv", ""),
    ("3.4", "tambons trained, early year", "7,424", "tambons_trained_early", 0, 1, "data/interim/rf_<early>.json", ""),
    ("3.4", "Bangkok districts left out of training, early year", "five", "bad_districts_early", 0, 1, "data/interim/dopa_tambon.parquet", "2019 adds 1047 and 1050 (khwaeng codes 10470100, 10500100 not in the boundary layer)"),
    ("3.4", "Bangkok districts left out of training, 2024", "five", "bad_districts_2024", 0, 1, "data/interim/dopa_tambon.parquet", ""),
    ("3.6, 4.3", "hold-out tests 'with the 2020 counts'; Table 3 panels A-C, Table 4 rows and Figure 3 say 2020", "2020", None, None, None, "text", "v3: 2019"),
    ("3.6 item 5", "night-time lights: 2020 layer with the 2020 counts", "2020 with 2020", None, None, None, "text", "v3: the 2020 layer with the 2019 counts (no 2019 layer on disk); built-up volume likewise"),
    ("4.4", "the 2020 registry layer and WorldPop 2020 correlated at 0.71", "2020 registry layer", None, None, None, "text", "v3: the December 2019 registry layer"),
    ("4.3", "ntl lowered median error in all four district and province tests (1 = yes)", "all four", "T4_ntl_medAPE_all_lower", 0, 1, P + "covariate_test.json", ""),
    ("4.3", "ntl median-error gain, smallest (points)", "0.02", "T4_ntl_medAPE_gain_min", 2, 1, P + "covariate_test.json", ""),
    ("4.3", "ntl median-error gain, largest (points)", "0.21", "T4_ntl_medAPE_gain_max", 2, 1, P + "covariate_test.json", ""),
    ("4.3", "province to tambon, early year: median error 17 covariates -> with ntl", "12.90", "T4_province_to_tambon_early_base_median_APE", 2, 1, P + "covariate_test.json", ""),
    ("4.3", "province to tambon, early year: median error with ntl", "12.68", "T4_province_to_tambon_early_ntl_median_APE", 2, 1, P + "covariate_test.json", ""),
    ("4.3", "ntl lowered RMSE in all six tests (1 = yes)", "all six", "T4_ntl_rmse_all_lower", 0, 1, P + "covariate_test.json", ""),
    ("4.3", "ntl RMSE gain, smallest (points)", "0.02", "T4_ntl_rmse_gain_min", 2, 1, P + "covariate_test.json", ""),
    ("4.3", "ntl RMSE gain, largest (points)", "0.36", "T4_ntl_rmse_gain_max", 2, 1, P + "covariate_test.json", ""),
    ("4.3", "built-up volume: largest median-error gain outside Bangkok (points)", "0.15", "T4_bvol_medAPE_gain_max", 2, 1, P + "covariate_test.json", ""),
    ("4.3", "built-up volume raised RMSE in all six tests (1 = yes)", "all six", "T4_bvol_rmse_all_higher", 0, 1, P + "covariate_test.json", ""),
    ("4.3", "built-up volume: Bangkok median-error rise, early year (points)", "0.34", "T4_bvol_bkk_rise_early", 2, 1, P + "covariate_test.json", ""),
    ("4.3", "built-up volume: Bangkok median-error rise, 2024 (points)", "0.39", "T4_bvol_bkk_rise_2024", 2, 1, P + "covariate_test.json", ""),
    ("4.3 / Table 4 notes", "out-of-bag R2 2024: 17 covariates", "0.43", "T4_oob_2024_base", 2, 1, P + "covariate_test.json", ""),
    ("4.3 / Table 4 notes", "out-of-bag R2 2024: with ntl", "0.44", "T4_oob_2024_ntl", 2, 1, P + "covariate_test.json", ""),
    ("4.3 / Table 4 notes", "out-of-bag R2 2024: with built-up volume", "0.46", "T4_oob_2024_bvol", 2, 1, P + "covariate_test.json", ""),
    ("4.2", "measures (of five besides the mean) on which the registry beats the house register", "four", "V1_nhso_wins", 0, 1, P + "province_2024.csv", ""),
    ("4.4", "share of the 1 km difference already present between provinces (%)", "about half", "D_resident_prov_over_1km", 0, 1, "province_2024.csv; 08_summary.json", ""),
]
T4 = [("district_to_tambon", "early", "District totals to tambons, early year", "9.99; 9.89; 9.96; 9.93; 0.03", "26.55; 26.44; 26.64; 26.50; 0.03"),
      ("province_to_tambon", "early", "Province totals to tambons, early year", "12.90; 12.68; 12.74; 12.71; 0.02", "33.58; 33.21; 33.66; 33.34; 0.05"),
      ("bangkok_city_to_khwaeng", "early", "Bangkok total to khwaeng, early year", "18.72; 18.78; 19.06; 18.65; 0.25", "27.74; 27.49; 28.10; 27.66; 0.14"),
      ("district_to_tambon", "2024", "District totals to tambons, 2024", "9.73; 9.71; 9.68; 9.70; 0.03", "25.72; 25.71; 25.87; 25.80; 0.03"),
      ("province_to_tambon", "2024", "Province totals to tambons, 2024", "12.54; 12.48; 12.52; 12.53; 0.06", "32.41; 32.22; 32.55; 32.39; 0.04"),
      ("bangkok_city_to_khwaeng", "2024", "Bangkok total to khwaeng, 2024", "17.64; 17.53; 18.03; 17.56; 0.17", "27.36; 27.24; 27.64; 27.39; 0.07")]
for test, g, lab, med, rmse in T4:
    for sc, vals, panel in (("median_APE", med, "A"), ("pct_RMSE", rmse, "B")):
        v = vals.split("; ")
        for name, cited in zip(("base", "ntl", "bvol", "ntl+bvol"), v[:4]):
            ROWS.append((f"Table 4 {panel}", f"{lab}: {name}", cited, f"T4_{test}_{g}_{name}_{sc}", 2, 1, P + "covariate_test.json", ""))
        ROWS.append((f"Table 4 {panel}", f"{lab}: SD of the 17-covariate forest", v[4], f"T4_{test}_{g}_sd_{sc}", 2, 1, P + "covariate_test.json", ""))
ROUNDED_SOURCES = ("holdout_extra.json", "summary.json", "08_summary.json", "access.csv", "covariate_test.json")


def fmt(x, dec, scale):
    if x is None or dec is None:
        return "" if x is None else str(x)
    x = float(x) * scale
    return f"{x:,.{dec}f}" if dec == 0 else f"{x:.{dec}f}"


def tie(x, dec, scale, src):
    """A value read from a rounded source whose stored digits end at a 5 just below
    the cited precision cannot be rounded to that precision with certainty."""
    if dec is None or x is None or not any(s in src for s in ROUNDED_SOURCES):
        return False
    s = f"{float(x) * scale:.{dec + 1}f}"
    return s.endswith("5") and abs(float(x) * scale - float(s)) < 1e-9


def main():
    runs = {name: compute(o, i, e) for name, (o, i, e) in RUNS.items()}
    for key, (stored, exact) in UNROUNDED.items():
        for k in runs.values():
            if key in k and abs(k[key] - stored) < 1e-9:
                k[key] = exact
    names = list(runs)
    with open(OUTFILE, "w", newline="") as f:
        wr = csv.writer(f)
        wr.writerow(["section", "quantity", "cited_in_draft3", *names, "changed_v1_to_v3", "changed_v2_to_v3",
                     "v1_reproduces_cited", "source_file", "rounding_tie", "note"])
        n_changed = 0
        for sec, what, cited, key, dec, scale, src, note in ROWS:
            if key is None:
                kind = "text" if src == "text" else "unchanged"
                vals = [cited, cited, note] if kind == "text" else [cited] * 3
                wr.writerow([sec, what, cited, *vals, "yes" if kind == "text" else "no", "", "", src, "", note])
                n_changed += kind == "text"
                continue
            x = {n: runs[n].get(key) for n in names}
            f_ = {n: fmt(x[n], dec, scale) for n in names}
            c = cited.replace(",", "").replace(";", " ").split(" ")[0]
            v1 = f_[names[0]]
            repro = "yes" if v1.replace(",", "") == c else ("n/a" if not c[:1].isdigit() else "NO")
            ch13 = "yes" if f_[names[0]] != f_[names[2]] else "no"
            ch23 = "yes" if f_[names[1]] != f_[names[2]] else "no"
            n_changed += ch13 == "yes"
            t = "yes" if any(tie(x[n], dec, scale, src) for n in names) else ""
            raw = ", ".join(f"{n.split('_')[0]} {x[n]:.4f}" for n in names if isinstance(x[n], (int, float, np.floating, np.integer)))
            wr.writerow([sec, what, cited, *[f_[n] for n in names], ch13, ch23, repro, src, t, "; ".join(z for z in [note, raw] if z)])
    print(f"{len(ROWS)} rows, {n_changed} changed from v1 to v3 -> {OUTFILE}")


if __name__ == "__main__":
    main()
