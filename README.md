# GridPop

A gridded population of Thailand on 3 arc-second cells (about 100 m), built from the healthcare beneficiary registry of the National Health Security Office (NHSO). Registry counts are spread over cells with buildings by a random-forest dasymetric model, the method used by WorldPop, and compared with the civil register, WorldPop and the 2025 Population and Housing Census.

- **Dashboard:** https://ramathibodi-hpsr.github.io/GridPop/
- **Data (CC BY 4.0):** https://doi.org/10.5281/zenodo.24563783 (always the latest version)
- **Code (MIT):** this repository

Health Policy and Systems Research (HPSR) Unit, Faculty of Medicine Ramathibodi Hospital, Mahidol University.

## Layers

| Layer | Who it counts | Dates |
|---|---|---|
| Registry | Everyone in the NHSO registry, except the 0.1–0.2% who could not be placed | Every December, 2013–2025 |
| UCS | Members of the Universal Coverage Scheme | December 2019 and December 2024 |
| Census-adjusted | The December 2024 registry layer, scaled in each province to the 2025 census | April 2025 |

The people who could not be placed have no province in the registry. In December 2024 they numbered 60,023, nearly all in the hospital networks of the Naval and Air Force Medical Departments. The areas these hospitals serve may therefore be undercounted in the registry and UCS layers. The census-adjusted layer matches each province's census total, so any undercount there is within provinces.

In the December 2020 layer, 2.25% of registrants had no right assigned. They are spread within their province, not within their unit's district.

The Zenodo record also holds summary tables by tambon (subdistrict), district and province.

## Method in short

1. **Control totals.** Members of the UCS and people with unresolved status and rights (STP) are counted in the district of their main contracting unit. Bangkok is one zone. Every other right is counted in its own province.
2. **Weights.** A random forest learns people per building from the civil register's tambon counts, using 18 covariates: buildings, roads, degree of urbanisation and night-time lights.
3. **Allocation.** Each control total is shared among the cells that hold at least one building, in proportion to the weights.
4. **Tests.** The forest is scored on provinces it never saw, by spreading district, province and Bangkok totals to tambons. Province totals are compared with the 2025 census.
5. **Access.** The share of people within 1, 2 and 5 km of a primary care unit is computed under each population layer.

Values below the control totals are model estimates, not counts of real people.

## Repository

| Path | Contents |
|---|---|
| `pipeline/` | The numbered steps that build, test and draw the grid, with `config.py` (paths, years, constants) |
| `results/` | Errors, prediction intervals and access shares written by the pipeline (table below) |
| `dashboard/` | Source of the dashboard. The template holds no results |
| `docs/` | The built dashboard that GitHub Pages serves. Never edit it by hand |
| `scripts/` | Builds and checks for the dashboard, `results/` and the Zenodo release, input converters, and a data-safety check |
| `legacy/` | The first notebooks of 2025, kept for the record. They no longer run and nothing uses them |

### Results files

| File in `results/` | Contents |
|---|---|
| `forest_fit_2019.json`, `forest_fit_2024.json` | Fit of the random forest, with R² when whole provinces are held out, and covariate importance |
| `accuracy_summary.json` | Province totals against the 2025 census, dissimilarity between the layers, and the district-to-tambon test |
| `holdout_extra.json` | Tests that spread province totals and Bangkok's total to tambons, and the 2024 test |
| `prediction_intervals.json` | 90% prediction intervals of tambon counts, and 95% intervals of the 2 km shares |
| `annual_accuracy.csv` | Civil-register total, fit and test errors for every December, 2013–2025 |
| `census_adjustment.json` | Summary of the census adjustment |
| `access.csv`, `access_by_region.csv` | Share of people within 1, 2 and 5 km of a primary care unit |
| `unit_placement.json` | Test of the rule for units without a usable coordinate |
| `covariate_test.json` | Night-time lights and built-up volume, added one at a time |
| `urbanisation_boundaries.json`, `degree_of_urbanisation_epoch.json` | Tests of the boundaries and the year of the urbanisation shares |

Names used in these files:

| Name | Meaning |
|---|---|
| `nhso`, `uc`, `dopa` | Beneficiary registry, UCS members, civil register |
| `V1` | Province totals against the 2025 census |
| `V2` | UCS and STP registrants per person in the civil register, by control zone |
| `V3` | Test: district totals spread to tambons, 2019 |
| `V3b`, `V3c`, `V3d` | The same test with province totals (2019), with Bangkok's total (2019), and with district totals (2024) |
| `V4` | Dissimilarity and correlation between the sources |
| `rf_per_building_province_cv` | The random forest used in the grid, scored on provinces left out of fitting |
| `ntl`, `bvol` | Night-time lights, built-up volume |
| `gadm_ours`, `ocha_ours` | Urbanisation shares recomputed on GADM or on OCHA boundaries |
| `APE`, `RMSE`, `D` | Absolute percentage error, root mean square error, index of dissimilarity |

The boundary tests count 5,926 GADM units: 5,924 tambons and two lakes.

## Run the pipeline

The versions in `pipeline/requirements.txt` were used with Python 3.14. Run the steps in this order from `pipeline/`:

```bash
python3 -m venv .venv && .venv/bin/pip install -r pipeline/requirements.txt
cd pipeline
../.venv/bin/python 00_census.py                    # 2025 census by province
../.venv/bin/python 01_units.py                     # grid, tambon raster, registry tables
../.venv/bin/python 02_covariates.py                # covariates of settled cells
../.venv/bin/python 03_weights.py                   # random-forest weights
../.venv/bin/python 04_allocate.py                  # registry counts spread within control units
../.venv/bin/python 05_validate.py                  # comparisons and the district test
../.venv/bin/python 08_resident.py                  # census-adjusted layer
../.venv/bin/python 06_access.py                    # access under each layer (reads the output of 08)
../.venv/bin/python 07_figures.py                   # figures, PNG and vector PDF
../.venv/bin/python 09_holdout_extra.py             # province, Bangkok and 2024 tests
../.venv/bin/python 10_covariate_test.py            # night-time lights and built-up volume
../.venv/bin/python 11_uncertainty.py               # prediction intervals
../.venv/bin/python 12_households_test.py           # houses as a covariate (not adopted)
# inputs of step 13 first:
../.venv/bin/python ../scripts/nhso_month_from_extract.py --outdir data/interim/annual/inputs 201312 201412 ... 202512
../.venv/bin/python ../scripts/dopa_csv_from_workbook.py --outdir data/interim/annual/inputs 2013 2014 ... 2025
../.venv/bin/python 13_annual.py                    # registry layer for every December, 2013–2025
../.venv/bin/python 14_agesex.py                    # experimental age and sex layers (not released)
../.venv/bin/python 15_urbanisation_boundaries.py   # urbanisation shares on other boundaries
../.venv/bin/python 15b_duc_epoch.py                # year of the published urbanisation shares
../.venv/bin/python 16_unit_placement.py            # placement of units without a usable coordinate
```

Most steps take a few minutes. On a desktop computer, step 11 takes about 13 minutes, steps 13 and 15 about 20 to 25, and steps 10 and 12 about 30.

## Input data

Nothing under `data/` or `output/` is in this repository. The registry extracts cannot be shared here, so the full pipeline runs only with access to them. Everything else comes from public sources. The team edited the tambon layer, and roads and facilities are read as processed by the [Thailand Primary Care Access repository](https://github.com/Ramathibodi-HPSR/thailand-primary-care).

| Input | Source | Version |
|---|---|---|
| Beneficiary registry: registered persons by right, province, main unit, sex and age (aggregate counts) | NHSO registry database, drawn by the project team under a memorandum of understanding. The NHSO publishes counts by right and main contracting unit from October 2017 onwards on [UC Info](https://ucinfo.nhso.go.th/ucinfo) (report 04) | December, 2013–2025 |
| Civil register: population and houses by tambon | Department of Provincial Administration (DOPA), https://stat.bora.dopa.go.th | 31 December, 2013–2025 |
| 2025 Population and Housing Census, by province | National Statistical Office | 1 April 2025 |
| Primary care units and their coordinates | NHSO unit registry, archived with the team's access map: https://doi.org/10.5281/zenodo.24533162 | 20 November 2026 |
| Administrative boundaries | OCHA and Royal Thai Survey Department, https://data.humdata.org/dataset/cod-ab-tha | Release of January 2022, with a tambon layer edited in June 2025 |
| Buildings: count and footprint area per cell | WorldPop gridded building patterns v1.1, from Google Open Buildings | 2023 footprints |
| Roads | OpenStreetMap, Geofabrik extract | November 2026 |
| Degree of Urbanisation shares | European Commission, Joint Research Centre, GHS-DUC R2023A | 2025 |
| Settlement and population grids, 1 km (steps 15 and 15b only) | European Commission, Joint Research Centre, GHS-SMOD and GHS-POP R2023A | GHS-SMOD 2020 and 2025; GHS-POP 2025 |
| Night-time lights, built-up volume | WorldPop covariate archive, https://data.worldpop.org/GIS/Covariates/Global_2015_2030/THA/ | 2020 and 2023; 2020 and 2024 |
| WorldPop population | `tha_ppp_2020_UNadj_constrained` and R2025A v1, https://data.worldpop.org | 2020 and 2025 |

`pipeline/config.py` lists the exact file names. Files in `data/gridded_pop/` belong to this project. Roads, facilities, WorldPop 2020 and the DOPA workbooks are read from sibling project folders; set `HPSR_DIR` to the folder that holds them.

## Build and check the dashboard

```bash
.venv/bin/python scripts/export_results.py     # results/ from output/
.venv/bin/python scripts/build_dashboard.py    # docs/ from output/
.venv/bin/python scripts/check_dashboard.py    # recomputes every number on the page
python3 -m http.server 8817 --bind 127.0.0.1 --directory docs   # preview at http://localhost:8817
```

`check_dashboard.py --bundle-only` runs the checks that need only `docs/`. The privacy guard and the recomputation need `output/`, so run the full check locally before every publication. The workflow `.github/workflows/pages.yml` runs them and publishes `docs/`; it is started by hand.

## Data protection

- The registry inputs are aggregate counts with no individual records, and they stay outside this repository.
- No layer or table shows a small rights group on its own. Province totals are the smallest areas with exact registry sums for all rights. In the UCS layer, district totals outside Bangkok are registry counts; no control zone holds 1 to 99 members.
- On the dashboard, 1 km values are rounded to the nearest 10, and lower values read "fewer than 10".
- `scripts/check_repo_safety.py` blocks commits of data, identifiers and files over 50 MB. Enable it once per clone with `git config core.hooksPath .githooks`.

## Citation

> Sitthirat P. GridPop: a gridded population of Thailand from the healthcare beneficiary registry, 2013–2025 [data set]. Version 1.1. Zenodo; 2026. https://doi.org/10.5281/zenodo.25447806

GitHub's "Cite this repository" button gives the same record (`CITATION.cff`). A paper describing the method is in preparation.

## Licence and credits

Code and the files in `results/`: MIT licence (`LICENSE`). Data on Zenodo and the GridPop layers in `docs/bundle/`: CC BY 4.0.

Buildings: Google Open Buildings, gridded by WorldPop (CC BY 4.0). Roads: © OpenStreetMap contributors (ODbL). Urbanisation: GHSL, European Commission, Joint Research Centre. Night-time lights: VIIRS, prepared by WorldPop (CC BY 4.0). Boundaries: OCHA and the Royal Thai Survey Department. Comparison layers in `docs/bundle/`: WorldPop 2020 and R2025A, © WorldPop (CC BY 4.0), summed to 1 km and rounded.
