
# GridPop

A 100 m gridded population of Thailand's Universal Coverage Scheme (UC) members. NHSO's registered UC population per unit and subdistrict is spread over the grid by a dasymetric model with built-up, night-light, road and urbanisation covariates. A second notebook adjusts WorldPop 2020 by the UC share instead.

Health Policy and Systems Research (HPSR) Unit, Faculty of Medicine Ramathibodi Hospital, Mahidol University.

## Origin

Split out of `Ramathibodi-HPSR/oneID` on 2026-11-24, from the local working copy. That copy was oneID commit `ebf3630` plus uncommitted changes to these files, last edited Aug–Sep 2025. The oneID repository keeps the outpatient-visit and survey analyses.

GridPop sits upstream of PC-Map (`Ramathibodi-HPSR/thailand-primary-care`). PC-Map v2 still uses WorldPop 2020 for its population layer.

## Contents

| Path | What it is |
|---|---|
| `gridded.ipynb` | Builds the 100 m covariate stack (cells 4–7), then fits the dasymetric model for UC population |
| `gridded_adjWorldPop.ipynb` | Variant: makes `UC_PERCENT_100m.tif` and scales WorldPop 2020 by it |
| `scripts/dasymetric.py` | Population models: random forest (`model_poprf`), linear (`model_poplr`), Bayesian (`model_pop_bayesian`, PyMC) |
| `scripts/process.py` | Shared cleaning utilities, copied from oneID |
| `scripts/check_repo_safety.py`, `.githooks/pre-commit` | Blocks commits of data, identifiers or files over 50 MB |
| `docs/covariates.md` | Covariate sources, as written in June 2025 |
| `patches/pypopRF-1277a23-cli-version.patch` | Local fix to WorldPop's pypopRF (see below) |

Run `git config core.hooksPath .githooks` once per clone.

## Data

Nothing under `data/` or `output/` is in git. The notebooks expect this layout:

```
data/gridded_pop/            registry and population tables, WorldPop, tha_adm/
data/gridded_pop/covariates/ raw covariates, 100 m layers, model outputs
output/                      population_grid*.shp
```

Since 2026-11-24 the inputs that cannot be downloaded again live on the Mac mini (account `rama-hpsr`) at `~/Desktop/HPSR_QUANTI/GridPop/data/`. The laptop keeps code only.

### Kept on the Mac mini

| File | What it is | Source |
|---|---|---|
| `nhso_pop_2020.csv`, `nhso_pop_2024.csv` | Registered population by month, right, province, unit, sex and age (aggregate) | NHSO ❓ request or extract |
| `dopa_pop_2020.csv`, `dopa_pop_2024.csv`, `data_dict-dopa_pop_*.xlsx` | Registered population by village | Department of Provincial Administration, stat.bora.dopa.go.th |
| `hosmap.csv` (2025-09-12), `hosmap_gis.csv` (2025-09-18) | NHSO unit registry snapshot. `hosmap_gis` has missing coordinates filled by Google geocoding in oneID `gis.ipynb` | NHSO. Later snapshots are in PC-Map (Git LFS) |
| `tha_adm.zip` | OCHA/RTSD boundaries, release 2022-01-21 (375,766,584 bytes) | HDX `cod-ab-tha`. HDX republished the set in Jan 2026 as `tha_admin_boundaries.shp.zip`, so this exact file may no longer be downloadable |
| `tha_adm/tha_admbnda_adm3_rtsd_20250628.*` | Edited tambon layer. PC-Map v2 uses the same name | Derived ❓ edits not recorded |
| `covariates/ROAD/`, `covariates/DUC/`, `covariates/PIB_COUNT.tif`, `covariates/PIB_TOTALAREA.tif` | Road lines, degree of urbanisation, building count and area | ❓ not recorded |
| `covariates/GRIDDED_POP.tif`, `covariates/UC_PERCENT_100m.tif` | Model outputs, 2025-06-28 | This repo |

### Download again when needed

| File | Source | Version and check |
|---|---|---|
| `tha_ppp_2020_UNadj_constrained.tif` | https://data.worldpop.org/GIS/Population/Global_2000_2020_Constrained/2020/BSGM/THA/tha_ppp_2020_UNadj_constrained.tif (CC BY 4.0) | 20,237,128 bytes, same size as the live file on 2026-11-24 |
| `covariates/BUILT_TOTAL/BUILT_TOTAL1–6.tif`, `covariates/BUILT_NRES/BUILT_NRES1–6.tif` | GHSL built-up surface, https://human-settlement.emergency.copernicus.eu/ghs_buS2023.php | R2023A, epoch 2025, 30 arcsec, 6 tiles each |
| `covariates/ANBH/ANBH_1–6.tif` | GHSL built-up height, https://human-settlement.emergency.copernicus.eu/ghs_buH2023.php | R2023A, 2018, 30 arcsec, 6 tiles |
| `covariates/NIGHTLIGHT.tif` | VIIRS monthly v10, `avg_rade9h`, https://eogdata.mines.edu/nighttime_light/monthly/v10/ (free login) | December 2024, 2,073,744,618 bytes ❓ which tile |
| `covariates/GID_THA_3.shp` | Probably GADM 4.1 level 3, https://geodata.ucdavis.edu/gadm/gadm4.1/shp/gadm41_THA_shp.zip ❓ | Only `.shp` and `.shx` were kept. No notebook reads it |
| `tha_adm/*_20220121.*` | Unzip `tha_adm.zip` | |

### Rebuild with code

| Files | How |
|---|---|
| `covariates/ANBH.tif`, `BUILT_TOTAL.tif`, `BUILT_NRES.tif` | Tile mosaics, `gridded.ipynb` cell 4 |
| `covariates/BLANK_100m.tif`, `DISTRICT_100m.tif`, `SUBDISTRICT_100m.tif` | From `tha_adm`, cell 5 |
| `covariates/*_100m.tif` (built-up, height, night light, PIB) | Reprojected to EPSG:32647 and resampled to 100 m, cell 6 |
| `covariates/DIST_TO_ROAD_100m.tif`, `DUC_share_100m.tif`, `VLDR_share_100m.tif` | From `ROAD` and `DUC`, cell 6 |
| `tha_ppp_2020_UNadj_constrained_100m.tif` | WorldPop aligned to the 100 m grid, cell 10 |
| `tha_ppp_2020_proj32647.tif` | WorldPop reprojected to EPSG:32647 ❓ code not found |
| `tha_adm/tha_admbnda_adm3_rtsd_20220121.csv` | CSV export of the adm3 shapefile |
| `output/population_grid.shp`, `output/population_grid_epsg32647.shp` | Vector grid from WorldPop, May 2025 ❓ code not found in either repo |

## pypopRF

WorldPop's random-forest tool, explored in June 2025 next to this work. Nothing in this repo imports it. To set it up again:

```bash
git clone https://github.com/wpgp/pypopRF && cd pypopRF
git checkout 1277a230c1c98dcb1ac842409c66ae4d6b935111
git apply ../GridPop/patches/pypopRF-1277a23-cli-version.patch
```

The patch hard-codes the CLI version string, because `from pypopRF import __version__` failed in that install.

## Data and privacy

- `nhso_pop_*` holds aggregate counts, not individuals. It is still NHSO data: keep it off git and off public pages.
- Run `python3 scripts/check_repo_safety.py` before any push. Nothing has been pushed yet. Creating a GitHub repository needs Percy's approval.
