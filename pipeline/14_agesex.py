"""Step 14: age-sex layers of the registry grid, December 2019 and 2024 (Percy, 25 Nov 2026).

Baseline method. The NHSO registry gives sex and single year of age for every right, by
main unit (UCS, WEL, STP) or by province (every other right). Registrants are put in 34
groups (male and female, 0-4, 5-9, ..., 75-79, 80+) and each group of each control unit is
spread with the paper's cell weights (weights_<year>.npy of step 3), exactly as step 4 spreads
the totals. So within a control zone (unit-placed rights) or a province (other rights) the
age-sex composition is uniform; a tambon's composition is the mix of its zone's and its
province's, in the proportions in which the two parts fall in it. The house register's age
structure is not used anywhere in the allocation: it is the truth the layer is scored against,
so using it would leak.

Validation, by tambon, against the DOPA age-sex counts of the same December (HRH
data/pop/grand/../age/pop_<year>.xlsx, read only; tambon codes there have six digits;
people with no age in the workbook, chiefly non-Thai residents and the central register, are
left out of the truth):
  D        index of dissimilarity of the 34-group distribution (share of people who would
           have to change group for the two compositions to match)
  err_0_14, err_65   absolute error in the share aged 0-14 and 65+ (percentage points)
Summaries: median and population-weighted mean over tambons, for all tambons, Bangkok,
and urban and rural tambons (urban: Degree of Urbanisation classes 21-30, that is urban
centres, dense, semi-dense and suburban, hold at least half the tambon's settled cells'
GADM-tambon shares; rural: the rest). The tested tambons are those of the hold-out tests
(boundary tambons outside the districts where DOPA counts khwaeng the layer lacks).

Benchmarks:
  district  each tambon gets its district's house-register composition: what the register
            alone gives if only district totals by age and sex are known
  national  each tambon gets the national house-register composition
WorldPop age-sex layers are not on disk and were not downloaded.

Registrants with an unknown age (age_no < 0) or sex (X) are left out and counted.

Outputs (output/agesex/):
  agesex_validation.json        summaries, counts left out, checks
  agesex_tambon_<year>.csv      per tambon: totals, 0-14 and 65+ shares (layer, register,
                                district benchmark), D for the layer and the benchmarks
  agesex_1km_<year>.tif         34 bands (band descriptions m_0_4 ... f_80p), persons per
                                30" block (about 1 km); 100 m layers are not written

Usage: ../.venv/bin/python 14_agesex.py
"""
import json

import numpy as np
import pandas as pd
import rasterio
from rasterio.transform import Affine

from config import BANGKOK, GRID_TIF, HOSMAP, HPSR, INTERIM, NHSO, NO_PROVINCE, OUT, UNIT_RIGHTS

YEARS = (2019, 2024)
AGE_DIR = HPSR / "HRH" / "data" / "pop" / "age"
OUTB = OUT / "agesex"
AGES = [f"{a}_{a + 4}" for a in range(0, 80, 5)] + ["80p"]
GROUPS = [f"{s}_{a}" for s in ("m", "f") for a in AGES]
BLOCK = 10
URBAN_DUC = ["duc_ucentre", "duc_duc", "duc_sduc", "duc_surb"]


def age_group(age):
    return np.where(age >= 80, 16, age // 5).astype(int)


def registry_by_group(year):
    """Registrants by control unit and age-sex group, as step 4 places them."""
    d = pd.read_csv(NHSO[year], dtype=str)
    d["m"] = pd.to_numeric(d.m_population)
    d["age"] = pd.to_numeric(d.age_no)
    d["province"] = d.province_code.str[:2]
    d.loc[d.province_code.isin(NO_PROVINCE), "province"] = "NA"
    left = {"unknown_age": int(d.m[d.age < 0].sum()), "unknown_sex": int(d.m[~d.sex_code.isin(["1", "2"])].sum()),
            "no_province": int(d.m[d.province == "NA"].sum()), "total": int(d.m.sum())}
    d = d[(d.age >= 0) & d.sex_code.isin(["1", "2"]) & (d.province != "NA")].copy()
    d["g"] = np.where(d.sex_code == "1", 0, 17) + age_group(d.age.to_numpy())
    unit = d.right_code.isin(UNIT_RIGHTS)
    d["hcode"] = d.hospital_code.str[4:]
    return d[unit], d[~unit], left


def dopa_by_group(year):
    x = pd.read_excel(AGE_DIR / f"pop_{year}.xlsx", dtype=str, keep_default_na=False)
    cols = list(x.columns)
    tam = x.iloc[:, 5] + "00"
    out = np.zeros((len(x), 34))
    for j, c in enumerate(cols[9:213]):  # <1, 1, ..., 100, >100 by sex: 204 columns
        k = j // 2
        age = 0 if k == 0 else k  # column pairs: <1 year, then 1 ... 100, then >100 (k = 101)
        sex = j % 2
        out[:, sex * 17 + int(age_group(np.array([age]))[0])] += pd.to_numeric(x[c].str.replace(",", ""))
    t = pd.DataFrame(out, columns=GROUPS).groupby(tam.to_numpy()).sum()
    total = pd.to_numeric(x["ผลรวมประชากรทั้งหมด"].str.replace(",", "")).groupby(tam.to_numpy()).sum()
    assert [c for c in cols[9:213]][0].startswith("ชาย") and cols[212].startswith("หญิง > 100"), cols[212]
    return t, total


def shares(m):
    m = np.asarray(m, float)
    return m / np.maximum(m.sum(axis=1, keepdims=True), 1e-12)


def metrics(p, q):
    """D, and absolute errors (points) in the 0-14 and 65+ shares, per row."""
    p, q = shares(p), shares(q)
    young = [i for s in (0, 17) for i in (s, s + 1, s + 2)]
    old = [i for s in (0, 17) for i in range(s + 13, s + 17)]
    return {"D": 100 * 0.5 * np.abs(p - q).sum(axis=1),
            "err_0_14": 100 * np.abs(p[:, young].sum(1) - q[:, young].sum(1)),
            "err_65": 100 * np.abs(p[:, old].sum(1) - q[:, old].sum(1)),
            "p_0_14": 100 * p[:, young].sum(1), "q_0_14": 100 * q[:, young].sum(1),
            "p_65": 100 * p[:, old].sum(1), "q_65": 100 * q[:, old].sum(1)}


def summarise(df, weight):
    out = {}
    for name, sel in [("all", np.ones(len(df), bool)), ("bangkok", df.bangkok.to_numpy()),
                      ("urban", df.urban.to_numpy() & ~df.bangkok.to_numpy()), ("rural", ~df.urban.to_numpy())]:
        s = df[sel]
        w = weight[sel]
        r = {"tambons": int(sel.sum())}
        for m in ["layer", "district", "national"]:
            for k in ["D", "err_0_14", "err_65"]:
                col = s[f"{k}_{m}"]
                r[f"{m}_{k}_median"] = round(float(col.median()), 3)
                r[f"{m}_{k}_weighted_mean"] = round(float(np.average(col, weights=w)), 3)
        out[name] = r
    return out


def main():
    OUTB.mkdir(parents=True, exist_ok=True)
    with rasterio.open(GRID_TIF) as src:
        profile = src.profile
        T, shape = src.transform, (src.height, src.width)
    tambons = pd.read_parquet(INTERIM / "tambons.parquet")
    by_idx = tambons.set_index("idx")
    settled = pd.read_parquet(INTERIM / "settled.parquet")
    cells = settled.cell.to_numpy()
    tidx = settled.idx.to_numpy()
    ntam = int(tambons.idx.max()) + 1
    tam_code = np.full(ntam, "", object)
    tam_code[by_idx.index.to_numpy()] = by_idx.tambon.to_numpy()
    duc = pd.read_parquet(INTERIM / "covariates.parquet", columns=URBAN_DUC)
    urban_share = pd.Series(duc.sum(axis=1).to_numpy()).groupby(tidx).mean()
    hos = pd.read_csv(HOSMAP, dtype=str)[["hcode", "catm6"]]
    dopa_all = pd.read_parquet(INTERIM / "dopa_tambon.parquet")
    zones_all = pd.read_parquet(INTERIM / "zones.parquet")
    result = {"groups": GROUPS, "years": {}}
    H, W = shape
    bh, bw = -(-H // BLOCK), -(-W // BLOCK)
    blk = (cells // W // BLOCK) * bw + (cells % W) // BLOCK

    for year in YEARS:
        w = np.load(INTERIM / f"weights_{year}.npy").astype("float64")
        Wt = np.bincount(tidx, weights=w, minlength=ntam)
        zones = zones_all[zones_all.year == year].set_index("district").zone
        dist_of_tam = pd.Series(tam_code).str[:4]
        zone_of_tam = zones.reindex(dist_of_tam).to_numpy()
        prov_of_tam = pd.Series(tam_code).str[:2].to_numpy()
        zcodes, zi = np.unique(np.where(pd.isna(zone_of_tam), "", zone_of_tam).astype(str), return_inverse=True)
        pcodes, pi = np.unique(prov_of_tam.astype(str), return_inverse=True)
        Wz = np.bincount(zi, weights=Wt, minlength=len(zcodes))
        Wp = np.bincount(pi, weights=Wt, minlength=len(pcodes))

        # Registry by group: unit rights to zones (masked or unknown units to the province pool)
        unit, other, left = registry_by_group(year)
        unit = unit.merge(hos, on="hcode", how="left")
        pooled = unit.catm6.isna() | (unit.hcode == "XXXXX")
        unit["zone"] = zones.reindex(unit.catm6.str[:4]).to_numpy()
        assert unit.loc[~pooled, "zone"].notna().all()
        Tz = np.zeros((len(zcodes), 34))
        zpos = {z: i for i, z in enumerate(zcodes)}
        g = unit[~pooled].groupby(["zone", "g"]).m.sum()
        for (z, gg), v in g.items():
            Tz[zpos[z], gg] += v
        Tp = np.zeros((len(pcodes), 34))
        ppos = {p: i for i, p in enumerate(pcodes)}
        g = pd.concat([other, unit[pooled]]).groupby(["province", "g"]).m.sum()
        for (p, gg), v in g.items():
            Tp[ppos[p], gg] += v
        # Tambon counts by group: zone part and province part, in proportion to the weights
        fz = np.divide(Wt, Wz[zi], out=np.zeros(ntam), where=Wz[zi] > 0)
        fp = np.divide(Wt, Wp[pi], out=np.zeros(ntam), where=Wp[pi] > 0)
        pred = Tz[zi] * fz[:, None] + Tp[pi] * fp[:, None]
        reg_tam = pd.read_csv(OUT / "validation" / f"tambon_{year}.csv", dtype={"tambon": str}).set_index("tambon").nhso
        chk = pd.Series(pred.sum(1), index=tam_code).drop("", errors="ignore")
        left["placed_with_age_sex"] = round(float(pred.sum()))
        left["check_max_rel_diff_vs_registry_tambons"] = float(((chk - reg_tam.reindex(chk.index)).abs() / reg_tam.reindex(chk.index).clip(lower=1)).max())

        # Truth and tested tambons
        q, qtot = dopa_by_group(year)
        dopa = dopa_all[dopa_all.year == year]
        bad = set(dopa.loc[~dopa.in_polygons & (dopa["pop"] > 0), "tambon"].str[:4])
        test = [t for t in tam_code[1:] if t and t[:4] not in bad and t in q.index and q.loc[t].sum() > 0]
        ti = pd.Series(np.arange(ntam), index=tam_code).reindex(test).to_numpy()
        P = pred[ti]
        Q = q.reindex(test).to_numpy()
        dist = pd.Index(test).str[:4]
        Qd = q.reindex(test).groupby(dist).transform("sum").to_numpy()
        Qn = np.tile(q.reindex(test).sum().to_numpy(), (len(test), 1))
        df = pd.DataFrame({"tambon": test, "district": dist, "province": pd.Index(test).str[:2],
                           "bangkok": pd.Index(test).str[:2] == BANGKOK,
                           "urban": urban_share.reindex(ti).to_numpy() >= 0.5,
                           "urban_share": urban_share.reindex(ti).to_numpy().round(3),
                           "layer_persons": P.sum(1).round(1), "register_persons_known_age": Q.sum(1),
                           "register_persons_all": qtot.reindex(test).to_numpy()})
        for m, A in [("layer", P), ("district", Qd), ("national", Qn)]:
            r = metrics(A, Q)
            for k in ("D", "err_0_14", "err_65"):
                df[f"{k}_{m}"] = r[k].round(3)
            if m != "national":
                df[f"share_0_14_{m}"] = r["p_0_14"].round(2)
                df[f"share_65_{m}"] = r["p_65"].round(2)
        df["share_0_14_register"] = metrics(Q, Q)["q_0_14"].round(2)
        df["share_65_register"] = metrics(Q, Q)["q_65"].round(2)
        df.to_csv(OUTB / f"agesex_tambon_{year}.csv", index=False)
        weight = df.register_persons_known_age.to_numpy()
        nat_layer = shares(pred.sum(0, keepdims=True))[0]
        nat_reg = shares(q.sum().to_numpy()[None, :])[0]
        result["years"][str(year)] = {
            "registrants_left_out": left,
            "register": {"tambon_codes_in_age_workbook": int(len(q)), "persons_known_age": int(q.to_numpy().sum()),
                         "persons_all": int(qtot.sum()), "tested_tambons": len(test)},
            "national_composition_D_layer_vs_register": round(float(100 * 0.5 * np.abs(nat_layer - nat_reg).sum()), 3),
            "national_share_0_14": {"layer": round(float(100 * nat_layer[[0, 1, 2, 17, 18, 19]].sum()), 2),
                                    "register": round(float(100 * nat_reg[[0, 1, 2, 17, 18, 19]].sum()), 2)},
            "national_share_65": {"layer": round(float(100 * nat_layer[list(range(13, 17)) + list(range(30, 34))].sum()), 2),
                                  "register": round(float(100 * nat_reg[list(range(13, 17)) + list(range(30, 34))].sum()), 2)},
            "tambons": summarise(df, weight)}
        print(year, json.dumps(result["years"][str(year)]["tambons"]["all"]), flush=True)

        # 1 km layer: 34 bands of persons per 30" block
        a_z = np.divide(Tz, Wz[:, None], out=np.zeros_like(Tz), where=Wz[:, None] > 0)
        a_p = np.divide(Tp, Wp[:, None], out=np.zeros_like(Tp), where=Wp[:, None] > 0)
        zi_c, pi_c = zi[tidx], pi[tidx]
        prof = profile.copy()
        prof.update(dtype="float32", count=34, height=bh, width=bw, nodata=None, compress="deflate", predictor=3,
                    tiled=True, blockxsize=256, blockysize=256,
                    transform=T * Affine.scale(BLOCK))
        with rasterio.open(OUTB / f"agesex_1km_{year}.tif", "w", **prof) as dst:
            for k in range(34):
                v = w * (a_z[zi_c, k] + a_p[pi_c, k])
                dst.write(np.bincount(blk, weights=v, minlength=bh * bw).reshape(bh, bw).astype("float32"), k + 1)
                dst.set_band_description(k + 1, GROUPS[k])
    (OUTB / "agesex_validation.json").write_text(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
