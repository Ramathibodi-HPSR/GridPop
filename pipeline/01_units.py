"""Step 1: the grid, the tambon raster and the registry tables by unit.

Outputs (data/interim/):
  tambon_idx.tif        int32 tambon index per 3" cell (0 = outside Thailand)
  tambons.parquet       idx, tambon / district / province codes, cells, area
  settled.parquet       flat cell index and tambon idx of every settled cell
                        (a cell with at least one Google building)
  dopa_tambon.parquet   DOPA registered population by tambon and year
  nhso_units.parquet    NHSO unit-anchored rights (UCS, WEL, STP) by unit, year
  nhso_prov.parquet     NHSO population by province, right group and year
  zones.parquet         district -> control zone for the unit-anchored rights
"""
import json

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from rasterio.features import rasterize

from config import (ADM3_SHP, BANGKOK, DOPA, GRID_TIF, HOSMAP, INTERIM, NHSO,
                    NO_PROVINCE, UC_RIGHTS, UNIT_RIGHTS, EARTH_RADIUS_M)


def cell_area_km2(transform, height):
    """Area of one 3" cell in each grid row (km2), on the sphere."""
    lat_top = transform.f + transform.e * np.arange(height)
    lat_bot = lat_top + transform.e
    dlon = np.radians(transform.a)
    r = EARTH_RADIUS_M / 1000
    return (r * r * dlon * np.abs(np.sin(np.radians(lat_top)) - np.sin(np.radians(lat_bot)))).astype("float32")


def read_dopa(path):
    d = pd.read_csv(path, dtype=str)
    d.columns = ["ym", "prov_id", "prov", "office_id", "office", "tam_id", "tam",
                 "vil_id", "vil", "male", "female", "total", "hh"]
    for c in ["male", "female", "total", "hh"]:
        d[c] = pd.to_numeric(d[c].str.replace(",", ""), errors="coerce")
    # Tambon rows; a tambon split between a district and a municipal registry
    # office appears once per office, so sum by tambon code.
    t = d[d.tam_id != "0"].groupby("tam_id", as_index=False)[["male", "female", "total"]].sum()
    national = d.loc[d.prov_id == "0", "total"].iloc[0]
    assert t.total.sum() == national, "tambon rows do not add up to the national total"
    return t.rename(columns={"tam_id": "tambon", "total": "pop"})


def main():
    INTERIM.mkdir(parents=True, exist_ok=True)
    with rasterio.open(GRID_TIF) as src:
        profile = src.profile
        transform, shape = src.transform, (src.height, src.width)
        bcount = src.read(1)

    # Tambon polygons, codes in the DOPA format (PPDDTT00)
    adm3 = gpd.read_file(ADM3_SHP)[["ADM3_PCODE", "ADM3_TH", "ADM2_TH", "ADM1_TH", "geometry"]]
    adm3["tambon"] = adm3.ADM3_PCODE.str[2:] + "00"
    adm3["district"] = adm3.tambon.str[:4]
    adm3["province"] = adm3.tambon.str[:2]
    adm3 = adm3.sort_values("tambon").reset_index(drop=True)
    adm3["idx"] = np.arange(1, len(adm3) + 1, dtype="int32")

    tidx = rasterize(zip(adm3.geometry, adm3.idx), out_shape=shape, transform=transform,
                     fill=0, all_touched=False, dtype="int32")
    prof = profile.copy()
    prof.update(dtype="int32", nodata=0, compress="deflate", predictor=2, tiled=True)
    with rasterio.open(INTERIM / "tambon_idx.tif", "w", **prof) as dst:
        dst.write(tidx, 1)

    area_row = cell_area_km2(transform, shape[0])
    flat_t = tidx.ravel()
    inside = flat_t > 0
    in_idx = np.flatnonzero(inside)
    ncell = np.bincount(flat_t, minlength=len(adm3) + 1)
    area = np.bincount(flat_t[in_idx], weights=area_row[in_idx // shape[1]], minlength=len(adm3) + 1)
    del in_idx

    settled = inside & (np.nan_to_num(bcount.ravel(), nan=0) > 0) & (bcount.ravel() != -99999)
    sidx = np.flatnonzero(settled)
    nset = np.bincount(flat_t[sidx], minlength=len(adm3) + 1)
    pd.DataFrame({"cell": sidx.astype("int64"), "idx": flat_t[sidx].astype("int32")}).to_parquet(
        INTERIM / "settled.parquet")

    tam = adm3.drop(columns="geometry").copy()
    tam["cells"] = ncell[tam.idx]
    tam["settled_cells"] = nset[tam.idx]
    tam["area_km2"] = area[tam.idx]
    tam["poly_area_km2"] = adm3.to_crs("EPSG:32647").area.values / 1e6
    tam.to_parquet(INTERIM / "tambons.parquet")
    adm3[["tambon", "district", "province", "geometry"]].to_parquet(INTERIM / "tambons_geo.parquet")

    # DOPA registered population by tambon
    dopa = []
    for year, path in DOPA.items():
        t = read_dopa(path)
        t["year"] = year
        t["in_polygons"] = t.tambon.isin(tam.tambon)
        dopa.append(t)
    dopa = pd.concat(dopa, ignore_index=True)
    dopa.to_parquet(INTERIM / "dopa_tambon.parquet")

    # NHSO registry
    hos = pd.read_csv(HOSMAP, dtype=str)[["hcode", "hname", "catm6", "latitude", "longitude"]]
    units, prov = [], []
    for year, path in NHSO.items():
        d = pd.read_csv(path, dtype=str)
        d["m"] = pd.to_numeric(d.m_population)
        d["province"] = d.province_code.str[:2]
        d.loc[d.province_code.isin(NO_PROVINCE), "province"] = "NA"
        d["group"] = np.where(d.right_code.isin(UC_RIGHTS), "UC",
                              np.where(d.right_code.isin(UNIT_RIGHTS), "STP", "OTHER"))
        u = d[d.right_code.isin(UNIT_RIGHTS)].copy()
        u["hcode"] = u.hospital_code.str[4:]
        u = u.groupby(["province", "hcode", "group"], as_index=False).m.sum()
        u = u.merge(hos, on="hcode", how="left")
        u["district"] = u.catm6.str[:4]
        u["year"] = year
        units.append(u)
        p = d.groupby(["province", "group"], as_index=False).m.sum()
        p["year"] = year
        prov.append(p)
    units = pd.concat(units, ignore_index=True)
    prov = pd.concat(prov, ignore_index=True)
    units.to_parquet(INTERIM / "nhso_units.parquet")
    prov.to_parquet(INTERIM / "nhso_prov.parquet")

    # Control zones for unit-anchored rights: the district where the unit sits.
    # Bangkok is one zone, since its units contract clinics across districts.
    # A district with no unit joins the nearest district (centroid) that has
    # one in the same province.
    dist_geo = adm3.dissolve(by="district", as_index=False)[["district", "province", "geometry"]]
    cent = dist_geo.to_crs("EPSG:32647").geometry.centroid
    dist_geo["x"], dist_geo["y"] = cent.x.values, cent.y.values
    zones = []
    for year in NHSO:
        u = units[(units.year == year) & units.district.notna()]
        # a unit's district must lie in the province of its registry code
        bad = u[u.district.str[:2] != u.province]
        has = set(u.district)
        z = dist_geo[["district", "province", "x", "y"]].copy()
        z["zone"] = np.where(z.province == BANGKOK, BANGKOK, z.district)
        for i, r in z[(z.province != BANGKOK) & ~z.district.isin(has)].iterrows():
            cand = z[(z.province == r.province) & z.district.isin(has)]
            j = ((cand.x - r.x) ** 2 + (cand.y - r.y) ** 2).idxmin()
            z.loc[i, "zone"] = cand.loc[j, "district"]
        z["year"] = year
        z["unit_present"] = z.district.isin(has)
        zones.append(z)
        print(f"{year}: units {u.hcode.nunique()}, districts without a unit "
              f"{(~z.unit_present & (z.province != BANGKOK)).sum()}, units outside their province {len(bad)}")
    pd.concat(zones, ignore_index=True).to_parquet(INTERIM / "zones.parquet")

    summary = {
        "grid_shape": shape, "tambons": int(len(adm3)),
        "tambons_without_cells": int((tam.cells == 0).sum()),
        "tambons_without_settled_cells": int((tam.settled_cells == 0).sum()),
        "settled_cells": int(len(sidx)),
        "dopa_unmatched": dopa[~dopa.in_polygons].groupby("year")["pop"].agg(["count", "sum"]).to_dict(),
        "nhso_unplaced": prov[prov.province == "NA"].groupby("year").m.sum().to_dict(),
        "nhso_units_without_hosmap": units[units.catm6.isna()].groupby("year").m.sum().to_dict(),
    }
    print(json.dumps(summary, indent=1, default=str))
    (INTERIM / "01_summary.json").write_text(json.dumps(summary, indent=1, default=str))


if __name__ == "__main__":
    main()
