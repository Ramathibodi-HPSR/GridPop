"""Step 6 (V5): does the population layer change measured access to primary care?

Share of people within 1, 2 and 5 km (straight line) of the nearest primary
care unit, for the PC-Map v2 networks of 2026 (class P alone, and all types),
under each population layer:
  worldpop_2020, worldpop_2025   WorldPop, as published
  gridpop_all_2024               GridPop, all NHSO rights
  gridpop_uc_2024                GridPop, UCS + WEL only (the people the network serves)
  gridpop_resident_2025          GridPop adjusted to the 2025 census

Facility rules follow PC-Map (decisions D1-D3 of 20 Nov 2026): the 2026
registry, units open to the public, class Z left out.

WorldPop and building counts rescaled to GridPop's or the census's province
totals split the gap into a between-province part and a within-province
(placement) part.

Units without a usable registry coordinate go to the mean location of the
buildings in their tambon (placement.py, 23 Dec 2026); until then they sat at
PC-Map's centre of population on WorldPop 2020 (old results in
output/xx_access_wp2020centre_20261126/).

Output: output/validation/access.csv, access_by_province.csv, access_by_region.csv
(five regions of the paper) and access_curves.csv (share within each distance, 0.1 to 10 km)
"""
import numpy as np
import pandas as pd
import rasterio
from scipy.spatial import cKDTree

from config import CENSUS_2025, EARTH_RADIUS_M, FACILITIES, GRID_TIF, INTERIM, OUT, WORLDPOP_R2025A
import importlib

v = importlib.import_module("05_validate")
import placement
RADII_KM = [1, 2, 5]
CURVE_KM = np.round(np.arange(0, 10.05, 0.1), 1)


def unit_xyz(lon, lat):
    lon, lat = np.radians(lon), np.radians(lat)
    return np.column_stack([np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)])


def nearest_km(tree, lon, lat):
    d, _ = tree.query(unit_xyz(lon, lat), k=1, workers=-1)
    return 2 * np.arcsin(np.minimum(d / 2, 1)) * EARTH_RADIUS_M / 1000


# Regions of the paper: the metropolitan region is Bangkok and its five neighbours
BMR = {"10", "11", "12", "13", "73", "74"}


def region(p):
    if p in BMR:
        return "Bangkok metropolitan region"
    if not str(p).isdigit():
        return None
    return {"3": "Northeast", "4": "Northeast", "5": "North", "6": "North", "8": "South", "9": "South"}.get(
        p[0], "Other central, eastern and western provinces")


def main():
    with rasterio.open(GRID_TIF) as src:
        T, shape = src.transform, (src.height, src.width)
    with rasterio.open(INTERIM / "tambon_idx.tif") as src:
        tidx_flat = src.read(1).ravel()
    tambons = pd.read_parquet(INTERIM / "tambons.parquet").set_index("idx")
    settled = pd.read_parquet(INTERIM / "settled.parquet")
    a = pd.read_parquet(INTERIM / "alloc_2024.parquet")
    cov_bcount = pd.read_parquet(INTERIM / "covariates.parquet", columns=["bcount"]).bcount.to_numpy()
    cells = settled.cell.to_numpy()
    lon = T.c + (cells % shape[1] + 0.5) * T.a
    lat = T.f + (cells // shape[1] + 0.5) * T.e
    prov = tambons.province.reindex(settled.idx.to_numpy()).to_numpy()
    def wp_layer(path):
        c_, v_ = v.worldpop_on_grid(shape, T, path)
        lo = T.c + (c_ % shape[1] + 0.5) * T.a
        la = T.f + (c_ // shape[1] + 0.5) * T.e
        pv = tambons.province.reindex(tidx_flat[c_]).fillna("NA").to_numpy()
        return lo, la, v_, pv

    wps = {"worldpop_2020": wp_layer(v.WORLDPOP_2020)}
    if WORLDPOP_R2025A[2025].exists():
        wps["worldpop_2025"] = wp_layer(WORLDPOP_R2025A[2025])

    f = pd.read_csv(FACILITIES, low_memory=False)
    f = f[(f.in_2026 == True) & (f.public_access == True) & (f.class_z_2026 != True) & f.lon.notna()]
    f = placement.place(f, placement.building_centres(settled, tambons.reset_index(), cov_bcount, lon, lat))
    print(f[f.type_2026 == "P"].xy_source.value_counts().to_string())
    nets = {"class_P": f[f.type_2026 == "P"], "all_types": f[f.type_2026.notna()]}

    rows, prov_rows, curves = [], [], []
    for net, ff in nets.items():
        tree = cKDTree(unit_xyz(ff.lon.to_numpy(), ff.lat.to_numpy()))
        d_cell = nearest_km(tree, lon, lat)
        all_pop = (a.uc + a.stp + a.other).to_numpy()
        layers = {}
        wp_km = {wname: nearest_km(tree, w[0], w[1]) for wname, w in wps.items()}
        for wname, (wlon, wlat, wval, wprov) in wps.items():
            d_wp = wp_km[wname]
            # WorldPop rescaled to GridPop's province totals: keeps WorldPop's placement
            # within provinces, so the gap to it from WorldPop is the between-province part
            scale = pd.Series(all_pop).groupby(prov).sum() / pd.Series(wval).groupby(wprov).sum()
            layers[wname] = (d_wp, wval, wprov)
            layers[f"{wname}_at_gridpop_province_totals"] = (d_wp, wval * scale.reindex(wprov).fillna(0).to_numpy(), wprov)
        # The same at census province totals (Heimdall H34): WorldPop's placement, and
        # building counts alone (no house-register pattern), each scaled to the census
        census = pd.read_csv(CENSUS_2025, dtype={"province": str}).set_index("province")["pop"]
        for wname, (wlon, wlat, wval, wprov) in wps.items():
            sc = census / pd.Series(wval).groupby(wprov).sum()
            layers[f"{wname}_at_census_province_totals"] = (wp_km[wname], wval * sc.reindex(wprov).fillna(0).to_numpy(), wprov)
        bc = cov_bcount
        layers["building_count_at_census_province_totals"] = (d_cell, bc * (census / pd.Series(bc).groupby(prov).sum()).reindex(prov).to_numpy(), prov)
        layers["gridpop_all_2024"] = (d_cell, all_pop, prov)
        layers["gridpop_uc_2024"] = (d_cell, a.uc.to_numpy(), prov)
        rpath = INTERIM / "resident_2025.parquet"
        if rpath.exists():
            layers["gridpop_resident_2025"] = (d_cell, pd.read_parquet(rpath).resident.to_numpy(), prov)
        for name, (d, pop, pv) in layers.items():
            r = {"network": net, "units": len(ff), "layer": name, "pop": round(float(pop.sum()))}
            for km in RADII_KM:
                r[f"within_{km}km_pct"] = round(float(100 * pop[d <= km].sum() / pop.sum()), 2)
            r["mean_km"] = round(float((pop * d).sum() / pop.sum()), 3)
            rows.append(r)
            h = np.histogram(d, bins=CURVE_KM, weights=pop)[0].cumsum() / pop.sum() * 100
            curves.append(pd.DataFrame({"network": net, "layer": name, "km": CURVE_KM[1:], "within_pct": h}))
            g = pd.DataFrame({"prov": pv, "pop": pop, "in1": pop * (d <= 1), "in2": pop * (d <= 2), "in5": pop * (d <= 5)}).groupby("prov").sum()
            g["within_2km_pct"] = 100 * g.in2 / g["pop"]
            g["within_5km_pct"] = 100 * g.in5 / g["pop"]
            g["network"], g["layer"] = net, name
            prov_rows.append(g.reset_index())
    out = pd.DataFrame(rows)
    out.to_csv(OUT / "validation" / "access.csv", index=False)
    pr = pd.concat(prov_rows)
    pr.to_csv(OUT / "validation" / "access_by_province.csv", index=False)
    rg = pr.assign(region=pr["prov"].map(region)).dropna(subset=["region"])
    assert rg.groupby("region")["prov"].nunique().sum() == 77
    rg = rg.groupby(["network", "layer", "region"])[["pop", "in1", "in2", "in5"]].sum()
    for km in RADII_KM:
        rg[f"within_{km}km_pct"] = (100 * rg[f"in{km}"] / rg["pop"]).round(2)
    rg["outside_2km"] = (rg["pop"] - rg["in2"]).round()
    rg.reset_index().to_csv(OUT / "validation" / "access_by_region.csv", index=False)
    pd.concat(curves).to_csv(OUT / "validation" / "access_curves.csv", index=False)
    print(out.to_string())


if __name__ == "__main__":
    main()
