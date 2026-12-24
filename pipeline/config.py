"""Shared paths and constants for the GridPop pipeline.

The pipeline replaces the two notebooks. It builds a 100 m (3 arc-second)
population grid of Thailand from the NHSO beneficiary registry:

  01_units.py       grid, tambon raster, registry tables by unit
  02_covariates.py  covariates on settled cells (cells with buildings)
  03_weights.py     random-forest density weights, trained on DOPA tambons
  04_allocate.py    NHSO counts spread over cells within their control units
  05_validate.py    comparisons with DOPA, WorldPop and the census

README.md lists the later steps (06 to 16) and the order to run them in.

Inputs that are not in git live under data/ (see README). Large shared inputs
(WorldPop 2020, OSM roads) stay in the sibling PC_GIS and PC_MAP folders.
"""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "gridded_pop"
INTERIM = ROOT / "data" / "interim"
OUT = ROOT / "output"

HPSR = Path(os.environ.get("HPSR_DIR", ROOT.parent))
PC_GIS = HPSR / "PC_GIS"
PC_MAP = HPSR / "PC_MAP"

# The paper's two years, December of each for both the registry and the civil register.
# The early year is 2019, not 2020, because December 2020 held 1.5 million registrants
# with no right assigned (code XXX, 2.25%, against 0.08% in December 2019). Every step
# loops over YEARS.
EARLY = 2019
YEARS = (EARLY, 2024)
# NHSO registry snapshots: month_no 201912 and 202412 of the team's extract of the
# registry database (scripts/nhso_month_from_extract.py).
NHSO = {2019: RAW / "nhso_pop_201912.csv", 2024: RAW / "nhso_pop_2024.csv"}
# DOPA registered population by tambon, 31 Dec 2562 and 31 Dec 2567. dopa_pop_2019.csv
# was written from DOPA's year-end workbook by scripts/dopa_csv_from_workbook.py (the
# workbook of 2024 equals the 2024 CSV row for row).
DOPA = {2019: RAW / "dopa_pop_2019.csv", 2024: RAW / "dopa_pop_2024.csv"}
# NHSO facility list of 20 Nov 2026, copied from PC-Map (data/raw/, archived in
# PC-Map's Zenodo release, DOI 10.5281/zenodo.24533162). Units are placed by catm6,
# their tambon code, so by district; the coordinates are carried but not used.
HOSMAP = RAW / "hosmap_2026-11-20.csv"
ADM3_SHP = RAW / "tha_adm" / "tha_admbnda_adm3_rtsd_20250628.shp"
DUC_SHP = RAW / "covariates" / "DUC" / "DUC.shp"
# WorldPop gridded building patterns v1.1 (Feb 2024), from Google Open Buildings,
# read from the files' own metadata
PIB_COUNT = RAW / "covariates" / "PIB_COUNT.tif"
PIB_AREA = RAW / "covariates" / "PIB_TOTALAREA.tif"
WORLDPOP_2020 = PC_GIS / "Dashboard" / "Data" / "tha_ppp_2020_UNadj_constrained.tif"
# WorldPop Global2 R2025A, constrained 100 m, scaled to UN WPP 2024 (1 January of each year)
WORLDPOP_R2025A = {y: RAW / "worldpop" / f"tha_pop_{y}_CN_100m_R2025A_v1.tif" for y in (2020, 2025)}
# WorldPop covariate archive (Global_2015_2030, THA): VIIRS night-time lights with gas
# flares filtered, a production covariate (2023 is the latest year, used
# for 2024), and GHSL built-up volume (m3 per cell) for the test in 10_covariate_test.py.
# The 2019 counts use the 2020 lights and the 2020 volume. Footprints are 2023 for every year.
_NTL = {2020: RAW / "worldpop_cov" / "tha_viirs_fvf_2020_100m_v1.tif",
        2024: RAW / "worldpop_cov" / "tha_viirs_fvf_2023_100m_v1.tif"}
NIGHT_LIGHTS = {2019: _NTL[2020], **_NTL}
_BVOL = {y: RAW / "worldpop_cov" / f"tha_built_V_GHS_U_wFGW_100m_v1_{y}.tif" for y in (2020, 2024)}
BUILT_VOLUME = {2019: _BVOL[2020], **_BVOL}
# DOPA year-end house counts by tambon (จำนวนบ้าน (หลังคาเรือน)), Dec 2562, 2563 and 2567,
# read in place (read only), for the test in 12_households_test.py
HOUSES = {y: HPSR / "HRH" / "data" / "pop" / "grand" / f"pop_{y}.xlsx" for y in (2019, 2020, 2024)}
# 2025 Population and Housing Census (NSO), 1 April 2025, persons by province of
# usual residence, read from Table 1 of the full report by pipeline/00_census.py
CENSUS_2025 = RAW / "census" / "census_2025_province.csv"
# OpenStreetMap roads from the Geofabrik extract, parsed by PC-Map scripts/v2/16_road_graph.py
ROAD_NODES = PC_MAP / "data" / "interim" / "v2" / "road_nodes.parquet"
ROAD_EDGES = PC_MAP / "data" / "interim" / "v2" / "road_edges.parquet"
FACILITIES = PC_MAP / "data" / "processed" / "v2" / "facilities.csv"

# The grid is the one of the building rasters: 3 arc-seconds, cell edges on
# whole multiples of 3", WGS84. WorldPop 2020 sits half a cell off this grid,
# so comparisons with it happen at 1 km or by unit, never cell by cell.
GRID_TIF = PIB_COUNT
RES_DEG = 1 / 1200

# NHSO right codes whose registrants are counted at their main unit (CUP);
# every other right is masked to the province (hospital_code ends in XXXXX).
UC_RIGHTS = ["UCS", "WEL"]
UNIT_RIGHTS = UC_RIGHTS + ["STP"]
# province_code values that are not provinces; these registrants cannot be placed
NO_PROVINCE = ["SN00", "SP00", "XXXX"]
BANGKOK = "10"

EARTH_RADIUS_M = 6_371_008.8
SEED = 20261125
