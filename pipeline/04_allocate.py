"""Step 4: spread registry counts over settled cells.

Layers per year, each a count per settled cell:
  uc     UCS + WEL registrants: each main unit's count goes to its control
         zone (the district it sits in; Bangkok as one zone), then to cells in
         proportion to the step-3 weights
  stp    STP registrants, the same way
  other  every other right: the province count, spread within the province.
         Each province is its own unit. Until 25 Nov 2026 Nong Khai (43) and
         Bueng Kan (38) were merged, because a Bueng Kan hospital still carries
         Nong Khai's code. Percy dropped the merge: that code only affects UCS
         and STP registrants, who are placed by the unit's own district, while
         the other rights carry a correct province code (civil servants, for
         example, have no main unit, and their province follows the house
         registration)
  dopa   DOPA registered population, spread within each tambon (within the
         district where DOPA counts khwaeng the boundary layer lacks): the
         same method applied to the civil registry, for comparison

Registrants whose province code is not a province (military networks SN00,
SP00 and XXXX) cannot be placed and are reported, not spread. Unit rows with a
masked or unknown unit join the province pool.

Outputs:
  data/interim/alloc_<year>.parquet   uc, stp, other, dopa per settled cell
  output/gridpop_<year>_all.tif       all NHSO rights (uc + stp + other)
  output/gridpop_<year>_uc.tif        UCS + WEL only (for PC-Map)
  output/dopa_dasy_<year>.tif         DOPA, same weights
  output/04_summary_<year>.json
"""
import json
import sys

import numpy as np
import pandas as pd
import rasterio

from config import BANGKOK, GRID_TIF, INTERIM, OUT


def spread(total_by_unit, unit_of_cell, w):
    """Cell counts: each unit's total in proportion to w within the unit."""
    wsum = pd.Series(w).groupby(unit_of_cell).sum()
    share = w / wsum.reindex(unit_of_cell).to_numpy()
    tot = total_by_unit.reindex(unit_of_cell).fillna(0).to_numpy()
    missing = total_by_unit.index.difference(wsum.index)
    assert total_by_unit.reindex(missing).sum() == 0, f"counts in units without cells: {list(missing)[:5]}"
    return (tot * share).astype("float32")


def write_grid(path, values, cells, profile):
    H, W = profile["height"], profile["width"]
    a = np.zeros(H * W, "float32")
    a[cells] = values
    prof = profile.copy()
    prof.update(dtype="float32", nodata=None, compress="deflate", predictor=3, tiled=True,
                blockxsize=512, blockysize=512, BIGTIFF="IF_SAFER")
    with rasterio.open(path, "w", **prof) as dst:
        dst.write(a.reshape(H, W), 1)


def main(years=(2020, 2024)):
    OUT.mkdir(exist_ok=True)
    with rasterio.open(GRID_TIF) as src:
        profile = src.profile
    settled = pd.read_parquet(INTERIM / "settled.parquet")
    tambons = pd.read_parquet(INTERIM / "tambons.parquet").set_index("idx")
    units_all = pd.read_parquet(INTERIM / "nhso_units.parquet")
    prov_all = pd.read_parquet(INTERIM / "nhso_prov.parquet")
    zones_all = pd.read_parquet(INTERIM / "zones.parquet")
    dopa_all = pd.read_parquet(INTERIM / "dopa_tambon.parquet")
    cells = settled.cell.to_numpy()
    tam_of_cell = tambons.tambon.reindex(settled.idx.to_numpy()).to_numpy()
    dist_of_cell = tambons.district.reindex(settled.idx.to_numpy()).to_numpy()
    prov_of_cell = tambons.province.reindex(settled.idx.to_numpy()).to_numpy()

    for year in years:
        w = np.load(INTERIM / f"weights_{year}.npy")
        units = units_all[units_all.year == year].copy()
        prov = prov_all[prov_all.year == year].copy()
        zones = zones_all[zones_all.year == year].set_index("district").zone
        zone_of_cell = zones.reindex(dist_of_cell).to_numpy()

        unplaced = units[units.province == "NA"].groupby("group").m.sum().to_dict()
        units = units[units.province != "NA"]
        no_loc = units.catm6.isna() | (units.hcode == "XXXXX")
        to_prov = units[no_loc].groupby(["province"]).m.sum()
        units = units[~no_loc]
        units["zone"] = zones.reindex(units.district).to_numpy()
        assert units.zone.notna().all()

        layers = {}
        for g in ["UC", "STP"]:
            tot = units[units.group == g].groupby("zone").m.sum()
            layers[g.lower()] = spread(tot, zone_of_cell, w)
        other = prov[(prov.group == "OTHER") & (prov.province != "NA")].set_index("province").m
        unplaced["OTHER"] = int(prov[(prov.group == "OTHER") & (prov.province == "NA")].m.sum())
        other = other.add(to_prov, fill_value=0)
        layers["other"] = spread(other, prov_of_cell, w)

        dopa = dopa_all[dopa_all.year == year]
        bad = set(dopa.loc[~dopa.in_polygons & (dopa["pop"] > 0), "tambon"].str[:4])
        unit_of_cell = np.where(pd.Series(dist_of_cell).isin(bad), dist_of_cell, tam_of_cell)
        dkey = np.where(dopa.tambon.str[:4].isin(bad), dopa.tambon.str[:4], dopa.tambon)
        layers["dopa"] = spread(dopa.groupby(dkey)["pop"].sum(), unit_of_cell, w)

        df = pd.DataFrame(layers)
        df.to_parquet(INTERIM / f"alloc_{year}.parquet")
        write_grid(OUT / f"gridpop_{year}_all.tif", (df.uc + df.stp + df.other).to_numpy(), cells, profile)
        write_grid(OUT / f"gridpop_{year}_uc.tif", df.uc.to_numpy(), cells, profile)
        write_grid(OUT / f"dopa_dasy_{year}.tif", df.dopa.to_numpy(), cells, profile)

        nhso_total = int(prov_all[prov_all.year == year].m.sum())
        summary = {
            "year": year,
            "nhso_total": nhso_total,
            "placed": {k: round(float(v.sum())) for k, v in layers.items()},
            "placed_nhso": round(float(df.uc.sum() + df.stp.sum() + df.other.sum())),
            "unplaced": unplaced,
            "moved_to_province_pool": int(to_prov.sum()),
            "zones": int(units.zone.nunique()),
            "max_cell": {k: round(float(v.max()), 1) for k, v in layers.items()},
        }
        (OUT / f"04_summary_{year}.json").write_text(json.dumps(summary, indent=1))
        print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main(tuple(int(a) for a in sys.argv[1:]) or (2020, 2024))
