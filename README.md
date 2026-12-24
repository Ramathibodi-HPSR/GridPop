
# GridPop

A 100 m gridded population of Thailand built from the NHSO healthcare beneficiary registry: every right in the main grid, and a separate layer for the Universal Coverage Scheme (UC). Registry counts are spread over the grid by a random-forest dasymetric model with building, road and urbanisation covariates, and compared with the DOPA civil registry, WorldPop and the 2020 census. The 2025 notebooks (UC only) are kept for the record.

Health Policy and Systems Research (HPSR) Unit, Faculty of Medicine Ramathibodi Hospital, Mahidol University.

## Origin

Split out of `Ramathibodi-HPSR/oneID` on 2026-11-24, from the local working copy. That copy was oneID commit `ebf3630` plus uncommitted changes to these files, last edited Aug–Sep 2025. The oneID repository keeps the outpatient-visit and survey analyses.

GridPop sits upstream of PC-Map (`Ramathibodi-HPSR/thailand-primary-care`). PC-Map v2 still uses WorldPop 2020 for its population layer.

## Pipeline (since 2026-11-25)

The notebooks no longer run as they are (several inputs are gone), and they spread one national UC total without keeping area totals. The scripts in `pipeline/` replace them and build the grid for every NHSO right, with a separate UC layer:

```bash
python3 -m venv .venv && .venv/bin/pip install -r pipeline/requirements.txt
cd pipeline
../.venv/bin/python 00_census.py     # 2025 census by province, from the NSO full report
../.venv/bin/python 01_units.py      # grid, tambon raster, registry tables (~40 s)
../.venv/bin/python 02_covariates.py # covariates on settled cells (~1 min)
../.venv/bin/python 03_weights.py    # random-forest weights, 2020 and 2024 (~1.5 min)
../.venv/bin/python 04_allocate.py   # NHSO counts spread within control units (~1.5 min)
../.venv/bin/python 05_validate.py   # comparisons and hold-out test (~4 min)
../.venv/bin/python 08_resident.py   # second layer: registry grid adjusted to the 2025 census
../.venv/bin/python 06_access.py     # access under each population layer (after 08: it reads the census-adjusted layer); units without a usable coordinate go to the mean location of the buildings in their tambon (placement.py)
../.venv/bin/python 07_figures.py    # paper figures
../.venv/bin/python 09_holdout_extra.py   # province, Bangkok and 2024 hold-out tests
../.venv/bin/python 10_covariate_test.py  # night-time lights and built-up volume, added one at a time (~10 min)
../.venv/bin/python 11_uncertainty.py     # tambon prediction intervals (conformal) and 95% intervals for the 2 km shares (~10 min)
../.venv/bin/python 12_households_test.py # houses per tambon as a covariate, with the leakage check and a census test
../.venv/bin/python ../scripts/diff_draft3_numbers.py  # every number of paper draft 3: v1 run against the current one
../.venv/bin/python 13_annual.py   # registry layer for every December 2013-2025 (~20 min), output/annual/; inputs first:
#   ../.venv/bin/python ../scripts/nhso_month_from_hrh.py --outdir data/interim/annual/inputs 201312 ... 202512
#   ../.venv/bin/python ../scripts/dopa_csv_from_workbook.py --outdir data/interim/annual/inputs 2013 ... 2025
../.venv/bin/python 14_agesex.py    # age-sex layers 2019 and 2024 (1 km), validated against DOPA by tambon, output/agesex/
../.venv/bin/python 15_urbanisation_boundaries.py  # urbanisation shares on OCHA tambons against JRC's GADM-based shares (~20 min); a sensitivity test, the grid keeps JRC's shares; needs GHS-SMOD and GHS-POP E2025 1 km from JRC (see the script)
../.venv/bin/python 15b_duc_epoch.py   # which epoch JRC's GHS-DUC shares are: recomputes them with the GHS-SMOD 2020 and 2025 layers (~10 s), output/validation/duc_epoch_check.json; also needs GHS-SMOD E2020 1 km
../.venv/bin/python 16_unit_placement.py  # does the rule for units without a usable coordinate change the access results: four rules and a hidden-location test (~1 min), output/validation/unit_placement.json
```

Run 08 before 06; once, the run behind draft 3 had them the other way round, which left stale access figures. Runs and backups: v1, the run behind draft 3 (June 2020 registry), in `output/xx_v1_20261125/` and `data/interim/xx_v1_20261125/`; v2 (December 2020 registry, PC-Map facility list, no Nong Khai–Bueng Kan merge; log `output/run_v2_20261125.log`) in `output/xx_v2_20261126/` and `data/interim/xx_v2_20261126/`; v3, the current one (December 2019 for both registers; log `output/run_v3_20261126.log`). `output/` still holds v2's 2020-named files, which v3 does not overwrite.

- **Access (23 Dec 2026, Percy):** 1,661 of the 11,804 class P units have no usable registry coordinate. They used to sit at PC-Map's centre of population on WorldPop 2020, which favoured that layer; they now sit at the mean location of the buildings in their tambon (two of them, whose tambon is not in the boundary layer, in their district). Within 2 km, WorldPop 2020 goes from 70.8% to 70.1% and the census-adjusted layer stays at 64.0%. The figures of the old rule are in `output/xx_access_wp2020centre_20261126/`. The dashboard carries the new ones since its build of 24 Dec 2026. The Zenodo files hold no access figures.

- **Years:** since 26 Nov 2026 (Percy) the paper's early year is December 2019 (31 Dec 2562) for both the registry and the civil register, so that the two share a date; December 2020 held 1.5 million registrants with no right assigned (right code XXX, 2.25%, against 0.08% in December 2019). `config.EARLY` and `config.YEARS` set the years for every step. The 2019 counts use the 2020 night-time lights and built-up volume (no 2019 file is on disk; nothing was downloaded), the 2023 footprints, and WorldPop 2020 as the comparison layer.

- **Grid:** 3 arc-seconds (about 90 m), the grid of WorldPop's building rasters; only cells with at least one Google building hold people.
- **Control units:** UCS, WEL and STP registrants by the district of their main unit (Bangkok as one zone); every other right by its own province. Until 25 Nov 2026 Nong Khai and Bueng Kan were one unit, because a Bueng Kan hospital still carries Nong Khai's code; Percy dropped the merge, since that code only touches UCS and STP registrants (placed by the unit's district) and the other rights carry a correct province (a civil servant's follows the house registration).
- **Weights:** a random forest trained on DOPA registered population by tambon (Stevens et al. 2015), from building, road and urbanisation covariates and, since 25 Nov 2026, night-time lights (step 10).
- **Outputs** (`output/`, not in git): `gridpop_<year>_all.tif`, `gridpop_<year>_uc.tif`, `dopa_dasy_<year>.tif` and `validation/`.

## Contents

| Path | What it is |
|---|---|
| `pipeline/` | The pipeline above |
| `gridded.ipynb` | Builds the 100 m covariate stack (cells 4–7), then fits the dasymetric model for UC population |
| `gridded_adjWorldPop.ipynb` | Variant: makes `UC_PERCENT_100m.tif` and scales WorldPop 2020 by it |
| `scripts/dasymetric.py` | Population models: random forest (`model_poprf`), linear (`model_poplr`), Bayesian (`model_pop_bayesian`, PyMC) |
| `scripts/process.py` | Shared cleaning utilities, copied from oneID |
| `scripts/check_repo_safety.py`, `.githooks/pre-commit` | Blocks commits of data, identifiers or files over 50 MB |
| `scripts/nhso_month_from_hrh.py`, `scripts/dopa_csv_from_workbook.py` | Write one month of HRH's NHSO file, or one year of HRH's DOPA workbooks, in the format the pipeline reads |
| `scripts/diff_draft3_numbers.py` | Every number of paper draft 3 recomputed from v1, v2 and v3 (`output/validation/v3_vs_draft3_numbers.csv`) |
| `reference/covariates_2025-06.md` | Covariate sources of the notebooks, as written in June 2025 (moved out of `docs/`, which GitHub Pages serves) |
| `dashboard/` | Source of the online dashboard: `index.html` (numbers left empty), `app.js`, `style.css`, province boundaries |
| `scripts/build_dashboard.py`, `scripts/check_dashboard.py` | Build `docs/` from `output/`; check every number on the page against its source |
| `docs/index.html`, `docs/app.js`, `docs/style.css`, `docs/bundle/` | The built dashboard (GitHub Pages serves `docs/`). Never edit by hand. Not `docs/data/`: `.gitignore` drops every `data/` folder |
| `patches/pypopRF-1277a23-cli-version.patch` | Local fix to WorldPop's pypopRF (see below) |

Run `git config core.hooksPath .githooks` once per clone.

## Data

Nothing under `data/` or `output/` is in git. The notebooks expect this layout:

```
data/gridded_pop/            registry and population tables, WorldPop, tha_adm/
data/gridded_pop/covariates/ raw covariates, 100 m layers, model outputs
output/                      population_grid*.shp
```

Since 2026-11-24 the inputs that cannot be downloaded again are kept by the project team, outside git, in `data/` of the working copy that runs the pipeline.

### Kept by the project team

| File | What it is | Source |
|---|---|---|
| `nhso_pop_201912.csv`, `nhso_pop_2024.csv` | Registered population by month, right, province, unit, sex and age (aggregate), December 2019 and December 2024, the two the pipeline reads since 26 Nov 2026 (Percy). `nhso_pop_201912.csv` is the rows with `month_no` 201912 of HRH's `data/pop/nhso/pop.csv` (387,900,575 bytes, December 2010–2025), written by `scripts/nhso_month_from_hrh.py` (601,198 rows); `nhso_pop_2024.csv` equals that file's 202412 rows (579,244 rows, checked 25 Nov 2026) | NHSO beneficiary registry database, drawn directly by the project team under a memorandum of understanding on data exchange for research. The NHSO also publishes counts by right and main contracting unit from October 2017 onwards (UC Info, https://ucinfo.nhso.go.th/ucinfo, report 04) |
| `nhso_pop_202012.csv` | December 2020, the same way; used in v2 (25–26 Nov 2026); kept | NHSO, as above |
| `nhso_pop_2020.csv` | The same for June 2020, used until 25 Nov 2026 (draft 3 of the paper); kept | NHSO, as above |
| `dopa_pop_2019.csv`, `dopa_pop_2020.csv`, `dopa_pop_2024.csv`, `data_dict-dopa_pop_*.xlsx` | Registered population and houses by registry office and tambon (no village rows), 31 December. `dopa_pop_2019.csv` was written on 26 Nov 2026 from HRH's `data/pop/grand/pop_2019.xlsx` by `scripts/dopa_csv_from_workbook.py`, after the same route reproduced every row of the 2020 and 2024 CSVs (they add four registry-office subtotal rows that no step reads). `data_dict-dopa_pop_2020.xlsx` is not a readable workbook (not a zip file) | Department of Provincial Administration, stat.bora.dopa.go.th |
| `../HRH/data/pop/grand/pop_2020.xlsx`, `pop_2024.xlsx` (read in place, step 12 only) | DOPA year-end registered population and houses (จำนวนบ้าน) by tambon, Dec 2563 and Dec 2567. Tambon populations and houses equal the `dopa_pop_*.csv` files, tambon for tambon (checked 26 Nov 2026) | Department of Provincial Administration, through the HRH project |
| `hosmap_2026-11-20.csv` | NHSO unit registry of 20 Nov 2026, the one the pipeline uses since 25 Nov 2026 (Percy): copied from PC-Map `data/raw/`, archived in PC-Map's Zenodo release (https://doi.org/10.5281/zenodo.24533162). It holds every unit of the 2020 and 2024 registries; against `hosmap_gis.csv` one unit changes district | NHSO, through PC-Map |
| `hosmap.csv` (2025-09-12), `hosmap_gis.csv` (2025-09-18) | Earlier NHSO unit registry snapshots, used until 25 Nov 2026. `hosmap_gis` has missing coordinates filled by Google geocoding in oneID `gis.ipynb` | NHSO |
| `tha_adm.zip` | OCHA/RTSD boundaries, release 2022-01-21 (375,766,584 bytes) | HDX `cod-ab-tha`. HDX republished the set in Jan 2026 as `tha_admin_boundaries.shp.zip`, so this exact file may no longer be downloadable |
| `tha_adm/tha_admbnda_adm3_rtsd_20250628.*` | Edited tambon layer. PC-Map v2 uses the same name | Derived ❓ edits not recorded |
| `covariates/PIB_COUNT.tif`, `covariates/PIB_TOTALAREA.tif` | Building count and footprint area per 3" cell | WorldPop gridded building patterns v1.1 (Feb 2024) from Google Open Buildings, pixel-intersected (PIB) method; read from the files' own metadata on 2026-11-25 |
| `covariates/DUC/` | GADM 4.1 tambons with the share of each GHSL Degree of Urbanisation class (urban centre to very low density rural) | GHSL Degree of Urbanisation ❓ who computed the shares |
| `covariates/ROAD/` | 2.84 million road lines, no attributes, no CRS | ❓ not recorded. The pipeline uses OSM roads from PC-Map instead |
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
| `worldpop_cov/tha_viirs_fvf_{2020,2023}_100m_v1.tif` | WorldPop covariates, VIIRS night-time lights with gas flares filtered, https://data.worldpop.org/GIS/Covariates/Global_2015_2030/THA/VIIRS/v1/fvf/ (no login) | 125,816,739 and 140,884,579 bytes, 2026-11-25; same grid as the building rasters |
| `worldpop_cov/tha_built_V_GHS_U_wFGW_100m_v1_{2020,2024}.tif` | WorldPop covariates, GHSL built-up volume, https://data.worldpop.org/GIS/Covariates/Global_2015_2030/THA/BuiltSettlement/v1/Built_volume/ (no login) | 55,372,030 and 55,579,448 bytes, 2026-11-25; same grid |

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

## Dashboard and data release (public since 2026-11-26)

A static page in `docs/`, built from the pipeline outputs, in the look of the PC-Map dashboard:
the grid at 1 km with a layer picker (registry December 2019 and 2024, UCS December 2019 and 2024, census-adjusted
2025, WorldPop 2020 and 2025) and a tab that maps the difference between any two layers, a province table, the
headline accuracy figures, the 2 km access figures and links to the Zenodo record.

- Dashboard: https://ramathibodi-hpsr.github.io/GridPop/ (GitHub Pages, published by the manual workflow `.github/workflows/pages.yml`)
- Data: https://doi.org/10.5281/zenodo.24563783 (all versions; version 1.0 is https://doi.org/10.5281/zenodo.24563784; version 1.1, https://doi.org/10.5281/zenodo.25447806, widens the Bangkok intervals of the tambon table), built by `scripts/build_release.py`

```bash
.venv/bin/python scripts/build_dashboard.py    # writes docs/ from output/ (~30 s)
.venv/bin/python scripts/check_dashboard.py    # recomputes every number from output/ (~25 s)
python3 -m http.server 8817 --bind 127.0.0.1 --directory docs   # preview at http://localhost:8817
```

- Every number on the page is a fact in `docs/bundle/facts.json`, computed by the build from a named file in `output/`
  (from the unrounded tables where the summary JSON keeps 2 decimals). The template `dashboard/index.html` holds no
  numbers, only `<span data-f="key" data-fmt="kind"></span>` slots. `check_dashboard.py` recomputes each fact
  independently, checks it against the pipeline's rounded summaries, and fails on any number on the page outside a
  fact slot or a fixed wording (units, years, licence).
- Privacy (Heimdall review, 25 Nov 2026): a 1 km value is not a count of real people but a model share of a control
  zone's or province's total, and no control zone holds 1–99 UCS registrants (one 2019 zone holds none; 26 Nov 2026 run). The protection is the size of
  those units and that STP and the other-rights pool never appear alone: no layer, table or fact separates them, nor
  gives the registry or UCS totals before placement or the breakdown of people left unplaced (`check_dashboard.py`
  fails on such keys or numbers). Rounding each 1 km cell to the nearest 10, with "fewer than 10" below that, is a
  display rule for model estimates, not the safeguard. Province totals are the smallest areas with exact registry sums.
- The page reads nothing from `data/`. The build reads no NHSO input; it reads the pipeline's `output/` and one public
  file under `data/`, the WorldPop 2025 raster (`data/gridded_pop/worldpop/`), and writes only its file name.
- Release (Percy, 26 Nov 2026): each Zenodo file gets its own privacy review before upload (Heimdall reviewed version 1.0). Version 1.1 (20 Dec 2026) changes only the 90% interval columns of Bangkok's 173 khwaeng, the same counts divided and multiplied by a wider factor, so it releases no new count; Heimdall checked the fix.
  NHSO publishes registry counts by right and main contracting unit for every province itself (UC Info,
  https://ucinfo.nhso.go.th/ucinfo, report 04), and Percy ruled on 25 Nov 2026 that releasing the grid raises no MOU
  problem. The notebooks' saved outputs were cleared before the first push; the history was not rewritten.
- `--bundle-only` runs the checks that need only `docs/` (for CI, where `output/` does not exist). The privacy value
  guard and the recomputation from `output/` run only in the full check, so run the full check on the Mac that holds
  `output/` before every publication.
- `.github/workflows/pages.yml` publishes `docs/` to GitHub Pages; it is started by hand.

## Data and privacy

- `nhso_pop_*` holds aggregate counts, not individuals. It is still NHSO data: keep it off git and off public pages.
- Run `python3 scripts/check_repo_safety.py` before any push.
