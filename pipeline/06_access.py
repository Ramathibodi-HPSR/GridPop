"""Step 6 (V5): does the population layer change PC-Map's access figures?

Share of people within 2 km and 5 km (straight line) of the nearest primary
care unit, for the PC-Map v2 networks of 2026 (class P alone, and all types),
under three population layers:
  worldpop_2020   WorldPop 2020, as PC-Map v2 uses now
  gridpop_all     GridPop 2024, all NHSO rights
  gridpop_uc      GridPop 2024, UCS + WEL only (the people the network serves)

Facility rules follow PC-Map (decisions D1-D3 of 20 Nov 2026): the 2026
registry, units open to the public, class Z left out.

Output: output/validation/access.csv and access_by_province.csv
"""
import numpy as np
import pandas as pd
import rasterio
from scipy.spatial import cKDTree

from config import EARTH_RADIUS_M, FACILITIES, GRID_TIF, INTERIM, OUT
import importlib

v = importlib.import_module("05_validate")
RADII_KM = [1, 2, 5]


def unit_xyz(lon, lat):
    lon, lat = np.radians(lon), np.radians(lat)
    return np.column_stack([np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)])


def nearest_km(tree, lon, lat):
    d, _ = tree.query(unit_xyz(lon, lat), k=1, workers=-1)
    return 2 * np.arcsin(np.minimum(d / 2, 1)) * EARTH_RADIUS_M / 1000


def main():
    with rasterio.open(GRID_TIF) as src:
        T, shape = src.transform, (src.height, src.width)
    with rasterio.open(INTERIM / "tambon_idx.tif") as src:
        tidx_flat = src.read(1).ravel()
    tambons = pd.read_parquet(INTERIM / "tambons.parquet").set_index("idx")
    settled = pd.read_parquet(INTERIM / "settled.parquet")
    a = pd.read_parquet(INTERIM / "alloc_2024.parquet")
    cells = settled.cell.to_numpy()
    lon = T.c + (cells % shape[1] + 0.5) * T.a
    lat = T.f + (cells // shape[1] + 0.5) * T.e
    prov = tambons.province.reindex(settled.idx.to_numpy()).to_numpy()
    wp_cell, wp_val = v.worldpop_on_grid(shape, T)
    wlon = T.c + (wp_cell % shape[1] + 0.5) * T.a
    wlat = T.f + (wp_cell // shape[1] + 0.5) * T.e
    wprov = tambons.province.reindex(tidx_flat[wp_cell]).fillna("NA").to_numpy()

    f = pd.read_csv(FACILITIES, low_memory=False)
    f = f[(f.in_2026 == True) & (f.public_access == True) & (f.class_z_2026 != True) & f.lon.notna()]
    nets = {"class_P": f[f.type_2026 == "P"], "all_types": f[f.type_2026.notna()]}

    rows, prov_rows = [], []
    for net, ff in nets.items():
        tree = cKDTree(unit_xyz(ff.lon.to_numpy(), ff.lat.to_numpy()))
        d_cell = nearest_km(tree, lon, lat)
        d_wp = nearest_km(tree, wlon, wlat)
        layers = {"worldpop_2020": (d_wp, wp_val, wprov),
                  "gridpop_all_2024": (d_cell, (a.uc + a.stp + a.other).to_numpy(), prov),
                  "gridpop_uc_2024": (d_cell, a.uc.to_numpy(), prov)}
        for name, (d, pop, pv) in layers.items():
            r = {"network": net, "units": len(ff), "layer": name, "pop": round(float(pop.sum()))}
            for km in RADII_KM:
                r[f"within_{km}km_pct"] = round(float(100 * pop[d <= km].sum() / pop.sum()), 2)
            r["mean_km"] = round(float((pop * d).sum() / pop.sum()), 3)
            rows.append(r)
            g = pd.DataFrame({"prov": pv, "pop": pop, "in2": pop * (d <= 2), "in5": pop * (d <= 5)}).groupby("prov").sum()
            g["within_2km_pct"] = 100 * g.in2 / g["pop"]
            g["within_5km_pct"] = 100 * g.in5 / g["pop"]
            g["network"], g["layer"] = net, name
            prov_rows.append(g.reset_index())
    out = pd.DataFrame(rows)
    out.to_csv(OUT / "validation" / "access.csv", index=False)
    pd.concat(prov_rows).to_csv(OUT / "validation" / "access_by_province.csv", index=False)
    print(out.to_string())


if __name__ == "__main__":
    main()
