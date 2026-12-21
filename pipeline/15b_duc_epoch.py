"""Step 15b: which epoch are JRC's GHS-DUC shares? 20 Dec 2026.

The GHS-DUC table of step 2 (data/gridded_pop/covariates/DUC) carries no epoch. Step 15 recomputes its
shares from GHS-SMOD and GHS-POP of 2025 and finds them close to JRC's (check_against_jrc in
output/validation/urbanisation_boundaries.json). This step repeats the recomputation with the 2020
settlement layer, so the supplement can say the epoch was identified (S1.3, S4) and how much the shares
move between the two settlement layers (S5). GHS-POP 2020 was not downloaded, so both recomputations
weight by GHS-POP 2025; the difference comes from the class map only.

Inputs: those of step 15, plus data/gridded_pop/covariates/GHS_SMOD/E2020/GHS_SMOD_E2020_GLOBE_R2023A_54009_1000_V2_0.tif
Output: output/validation/duc_epoch_check.json
"""
import importlib
import json

import geopandas as gpd
import numpy as np

from config import DUC_SHP, OUT

s15 = importlib.import_module("15_urbanisation_boundaries")
SMOD_2020 = s15.COV / "GHS_SMOD" / "E2020" / "GHS_SMOD_E2020_GLOBE_R2023A_54009_1000_V2_0.tif"
OUTFILE = OUT / "validation" / "duc_epoch_check.json"


def summary(d):
    return {"max_abs_diff_median": round(float(np.median(d)), 4),
            "share_units_within_0.05": round(float((d < 0.05).mean()), 4)}


def main():
    duc = gpd.read_file(DUC_SHP)
    if duc.crs is None:
        duc = duc.set_crs("EPSG:4326")
    duc = duc.reset_index(drop=True)
    jrc = duc[s15.DUC_COLS].fillna(0).to_numpy()
    sh25 = s15.shares(duc.geometry)
    s15.SMOD_TIF = SMOD_2020
    sh20 = s15.shares(duc.geometry)
    ok = ~(np.isnan(sh25).any(1) | np.isnan(sh20).any(1))
    d25 = np.abs(sh25[ok] - jrc[ok]).max(1)
    d20 = np.abs(sh20[ok] - jrc[ok]).max(1)
    dep = np.abs(sh25[ok] - sh20[ok]).max(1)
    moved = dep > 0.05
    out = {"gadm_units": int(len(duc)), "units_compared": int(ok.sum()),
           "pop_weights": "GHS-POP R2023A E2025 for both epochs",
           "jrc_vs_ours_smod2025": summary(d25), "jrc_vs_ours_smod2020": summary(d20),
           "units_differing_2020_vs_2025_over_0.05": int(moved.sum()),
           "share_units_differing_2020_vs_2025_over_0.05": round(float(moved.mean()), 4),
           "among_those_jrc_closer_to_2025": round(float((d25[moved] < d20[moved]).mean()), 4)}
    OUTFILE.write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
