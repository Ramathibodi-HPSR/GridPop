"""Step 8: the second layer, registered population adjusted to the 2025 census.

Layer 1 (step 4) places NHSO registrants where the registry anchors them.
Layer 2 rescales it so that each province matches the 2025 census, which
counts people where they usually live:

  resident_c = registered_c * C_p / R_p

where C_p is the census count of province p (1 April 2025) and R_p the
registry grid's count (December 2024). Within each province the registry's
own placement is kept.

A two-factor version (separate factors for municipal and non-municipal areas,
which the census reports) was tried and dropped: DOPA's municipal registry
offices hold 35% of registrants, against 51% of people in municipal areas in
the census, because many small municipalities have no registry office of
their own. The municipal factor then measured that mismatch (up to 5.3), not
where residents are. The summary keeps both shares for the record.

Outputs:
  data/interim/resident_2025.parquet       resident count per settled cell
  output/gridpop_2025_resident.tif
  output/validation/resident_factors.csv   census / registry by province
  output/08_summary.json
"""
import json

import numpy as np
import pandas as pd
import rasterio

from config import BANGKOK, CENSUS_2025, DOPA, GRID_TIF, INTERIM, OUT, WORLDPOP_R2025A
import importlib

alloc = importlib.import_module("04_allocate")
val = importlib.import_module("05_validate")
MUNICIPAL_OFFICES = ("ท้องถิ่นเทศบาล", "ท้องถิ่นเมืองพัทยา")


def dopa_municipal_share():
    """Share of DOPA registrants (December 2024) recorded by municipal registry
    offices, Bangkok counted as municipal as in the census."""
    d = pd.read_csv(DOPA[2024], dtype=str)
    d.columns = ["ym", "prov_id", "prov", "office_id", "office", "tam_id", "tam",
                 "vil_id", "vil", "male", "female", "total", "hh"]
    d["total"] = pd.to_numeric(d.total.str.replace(",", ""), errors="coerce")
    t = d[d.tam_id != "0"]
    mun = t.office.str.startswith(MUNICIPAL_OFFICES) | (t.tam_id.str[:2] == BANGKOK)
    return float(t.loc[mun, "total"].sum() / t.total.sum())


def main():
    with rasterio.open(GRID_TIF) as src:
        profile = src.profile
    settled = pd.read_parquet(INTERIM / "settled.parquet")
    tambons = pd.read_parquet(INTERIM / "tambons.parquet").set_index("idx")
    a = pd.read_parquet(INTERIM / "alloc_2024.parquet")
    reg = (a.uc + a.stp + a.other).to_numpy()
    prov = tambons.province.reindex(settled.idx.to_numpy()).to_numpy()
    census = pd.read_csv(CENSUS_2025, dtype={"province": str}).set_index("province")

    r = pd.DataFrame({"registered": pd.Series(reg).groupby(prov).sum()})
    r["census"] = census["pop"].reindex(r.index)
    r["factor"] = r.census / r.registered
    r["name"] = census.name_en.reindex(r.index)
    r.to_csv(OUT / "validation" / "resident_factors.csv")

    res = (reg * r.factor.reindex(prov).to_numpy()).astype("float32")
    pd.DataFrame({"resident": res}).to_parquet(INTERIM / "resident_2025.parquet")
    alloc.write_grid(OUT / "gridpop_2025_resident.tif", res, settled.cell.to_numpy(), profile)

    summary = {
        "resident_total": round(float(res.sum())),
        "census_total": int(census["pop"].sum()),
        "registered_total": round(float(reg.sum())),
        "factor_range": [round(float(r.factor.min()), 3), round(float(r.factor.max()), 3)],
        "factor_bangkok": round(float(r.loc[BANGKOK, "factor"]), 4),
        "provinces_factor_above_1": int((r.factor > 1).sum()),
        "census_municipal_share": round(float((census.pop_municipal.sum() + census.loc[BANGKOK, "pop"]) / census["pop"].sum()), 4),
        "dopa_municipal_office_share": round(dopa_municipal_share(), 4),
    }
    # How far WorldPop 2025 still differs once both match the census by province
    with rasterio.open(GRID_TIF) as src:
        T, shape = src.transform, (src.height, src.width)
    with rasterio.open(INTERIM / "tambon_idx.tif") as src:
        tidx_flat = src.read(1).ravel()
    wc, wv = val.worldpop_on_grid(shape, T, WORLDPOP_R2025A[2025])
    tam_cell = tambons.tambon.reindex(settled.idx.to_numpy()).to_numpy()
    tam_wp = tambons.tambon.reindex(tidx_flat[wc]).fillna("outside").to_numpy()
    ok = tam_wp != "outside"
    t = pd.DataFrame({"resident": pd.Series(res).groupby(tam_cell).sum(),
                      "registered": pd.Series(reg).groupby(tam_cell).sum(),
                      "worldpop": pd.Series(wv[ok]).groupby(tam_wp[ok]).sum()}).fillna(0)
    cells = settled.cell.to_numpy()
    blk = lambda c: (c // shape[1] // 10) * (shape[1] // 10 + 1) + (c % shape[1]) // 10
    b = pd.DataFrame({"resident": pd.Series(res).groupby(blk(cells)).sum()}).join(
        pd.Series(wv).groupby(blk(wc)).sum().rename("worldpop"), how="outer").fillna(0)
    summary["D_resident_vs_worldpop2025"] = {
        "province": round(float(val.dissimilarity(*[t[c].groupby(t.index.str[:2]).sum() for c in ("resident", "worldpop")])), 4),
        "district": round(float(val.dissimilarity(*[t[c].groupby(t.index.str[:4]).sum() for c in ("resident", "worldpop")])), 4),
        "tambon": round(float(val.dissimilarity(t.resident, t.worldpop)), 4),
        "1km": round(float(val.dissimilarity(b.resident, b.worldpop)), 4),
    }
    gap = t.groupby(t.index.str[:4])[["resident", "registered"]].sum()
    gap["gap"] = gap.resident - gap.registered
    gap.to_csv(OUT / "validation" / "gap_district_2025.csv")
    summary["gap_total"] = round(float(gap.gap.sum()))
    summary["gap_positive_districts"] = int((gap.gap > 0).sum())
    summary["gap_sum_positive"] = round(float(gap.gap[gap.gap > 0].sum()))
    (OUT / "08_summary.json").write_text(json.dumps(summary, indent=1))
    print(json.dumps(summary, indent=1))
    print(r.sort_values("factor")[["name", "factor"]].round(3).iloc[np.r_[0:6, -10:0]].to_string())


if __name__ == "__main__":
    main()
