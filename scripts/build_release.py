"""Assemble the Zenodo release of GridPop in release/ (not in git).

  .venv/bin/python scripts/build_release.py

Copies the released grids under plain names, builds the summary tables
(tambon, district, province; 90% prediction intervals for the
December 2019 and 2024 tambon counts, from step 11), and
writes SHA256SUMS.txt and README.txt. Nothing here is uploaded: every file gets a privacy
review first, and the upload is made by hand.

Released: the registry layer (every NHSO right) for every
December 2013-2025, the UCS layer for December 2019 and 2024, and the
census-adjusted layer for 2025. Never the DOPA dasymetric layers.
"""
import hashlib
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "output"
REL = ROOT / "release"
DOI = "10.5281/zenodo.24563783"  # concept DOI, all versions (v1.0 is 10.5281/zenodo.24563784)

GRIDS = {f"GridPop_registry_{y}12.tif": OUT / "annual" / f"gridpop_{y}_all.tif" for y in range(2013, 2026)}
GRIDS |= {
    "GridPop_UCS_201912.tif": OUT / "gridpop_2019_uc.tif",
    "GridPop_UCS_202412.tif": OUT / "gridpop_2024_uc.tif",
    "GridPop_census-adjusted_2025.tif": OUT / "gridpop_2025_resident.tif",
}

README = f"""GridPop: a gridded population of Thailand from the healthcare beneficiary registry, 2013-2025
DOI: https://doi.org/{DOI} (all versions)
Version: 1.1 (December 2026); the change is described in README_tables.txt
Licence: Creative Commons Attribution 4.0 International (CC BY 4.0)
Author: Peerasit Sitthirat (ORCID 0000-0002-7984-4745), Chakri Naruebodindra Medical
Institute, Faculty of Medicine Ramathibodi Hospital, Mahidol University

What this is
  Population counts of Thailand on a grid of 3 arc-seconds (about 100 m), built from
  the beneficiary registry of the National Health Security Office (NHSO). Registry
  counts are spread over the cells with buildings: members of the Universal Coverage
  Scheme (UCS, including WEL) and people with unresolved status and rights (STP) within
  the district of their main unit (Bangkok as one zone; a district without a main unit
  joins the nearest district of the same province that has one), every other right
  within its province. The weights come from a random-forest model of people per
  building, trained for each year on the civil register's tambon counts of that December.

Years
  The layers of December 2019 and December 2024 are those of the paper. The other
  years apply the same method to that December's registry and civil register. Every
  year uses the same building footprints (Google Open Buildings, 2023, gridded by
  WorldPop), roads and urbanisation shares; night-time lights come from the nearest
  year available (2020 for 2013-2021, 2023 for 2022-2025). Early years therefore place
  people on the 2023 settlement pattern. Registrants of units that had closed by 2026
  are spread within their province.

Files
  GridPop_registry_YYYY12.tif       everyone in the NHSO registry with a health-insurance
                                    right, December of each year 2013-2025
  GridPop_UCS_YYYY12.tif            members of the Universal Coverage Scheme (gold card),
                                    December 2019 and December 2024
  GridPop_census-adjusted_2025.tif  the registry layer of December 2024, scaled in each
                                    province to the 2025 Population and Housing Census
                                    (1 April 2025); placement within provinces kept
  gridpop_tambon.csv, gridpop_district.csv, gridpop_province.csv
                                    summary tables (see README_tables.txt)
  SHA256SUMS.txt                    checksums

Grid
  GeoTIFF, WGS84 (EPSG:4326), 3 arc-second cells, float32, people per cell. Cells
  without a building hold 0. Values are model estimates: below the district they
  are a model, not a register; read a single cell as an estimate.

Not included
  No unit-level NHSO counts (by unit, right, sex and age) are redistributed.
  People the registry gives no province are left out of the registry and UCS layers:
  60,023 (0.09%) in December 2024, nearly all in the hospital networks of the Naval and
  Air Force Medical Departments. The areas these hospitals serve may therefore be
  undercounted. The census-adjusted layer matches each province's census total, so any
  undercount there is within provinces.

Sources and credits
  NHSO beneficiary registry (aggregate counts). Civil register: Department of Provincial
  Administration. 2025 Population and Housing Census: National Statistical Office.
  Buildings: Google Open Buildings, gridded by WorldPop (CC BY 4.0). Roads: OpenStreetMap
  contributors (ODbL). Urbanisation: GHSL Degree of Urbanisation. Night-time lights: VIIRS,
  as prepared by WorldPop (CC BY 4.0). Boundaries: OCHA/RTSD via HDX.

Code and dashboard
  Pipeline (MIT licence): https://github.com/Ramathibodi-HPSR/GridPop
  Dashboard: https://ramathibodi-hpsr.github.io/GridPop/

Cite as
  Sitthirat P. GridPop: a gridded population of Thailand from the healthcare
  beneficiary registry, 2013-2025 [data set]. Version 1.1. Zenodo; 2026. doi:{DOI}
"""


TABLES_README = """GridPop summary tables
Counts of people (whole persons, rounded after summing the grid's fractional cell values).

Files
  gridpop_tambon.csv     one row per tambon (subdistrict)
  gridpop_district.csv   one row per district (amphoe; khet in Bangkok)
  gridpop_province.csv   one row per province

Columns
  adm3_pcode / adm2_pcode / adm1_pcode   OCHA/RTSD boundary codes (HDX cod-ab-tha)
  name_th, district_th, province_th      Thai names from the same boundaries; province_en in English
  registry_YYYY12        everyone in the NHSO registry with a health-insurance right, December YYYY
  ucs_YYYY12             members of the Universal Coverage Scheme (gold card, including WEL)
  census_adjusted_2025   the registry layer of December 2024 scaled in each province to the
                         2025 census (registry count x census / registry, by province)
  *_lo90, *_hi90         (tambon table only) 90% prediction interval of the tambon count

Prediction intervals (tambon table, December 2019 and December 2024 only)
  The interval for a tambon count c is [c / f, c x f]. Outside Bangkok, f is the 90%
  half-width factor of split conformal intervals for district totals spread to tambons
  (pipeline step 11, hold-out by province against the civil register's tambon counts), the
  step that places UCS, WEL and STP registrants. Bangkok is one control zone: all of its
  registrants are spread from one city total. Its khwaeng therefore take f from the test
  that spreads the city total to its khwaeng: the factor at the 90th percentile of
  Bangkok's own hold-out errors there, 1.78 for 2019 and 1.70 for 2024.
  The same factor is applied to the registry (all rights) and to the UCS layer. Outside
  Bangkok, the registry layer spreads only UCS, WEL and STP registrants within districts;
  every other right is spread within its province, which the interval does not cover, so
  for the registry layer the interval describes the district-to-tambon allocation step only.
  The census-adjusted layer has no interval: its province factor and placement were not
  tested this way. District and province totals have no interval.
  Changed in version 1.1 (December 2026): version 1.0 took Bangkok's factor from the
  district test (1.44 for 2019, 1.40 for 2024), a step never used in Bangkok; in the 2019
  city test that factor held only 75% of khwaeng counts. Only the eight interval columns
  of Bangkok's 173 khwaeng changed. The counts, the grids and the district and province
  tables are as in version 1.0. README.txt now carries the data set's current title and
  the DOI for all versions.

Where the totals come from
  Province totals of both layers are registry counts placed by unit and province. District
  totals of the UCS layer are registry counts by the district of the main unit, except in
  Bangkok (one zone, so its districts are modelled) and in the few districts without a main
  unit, which join the nearest district of the same province that has one (both then hold
  modelled shares of the joint total). District
  totals of the registry layer include a modelled share of the province's other rights.
  Below the district, every count is a model estimate.
"""


def build_tables():
    import json

    import pandas as pd
    val = OUT / "validation"
    tab = pd.read_parquet(ROOT / "data" / "interim" / "tambons.parquet")  # public OCHA/RTSD boundaries
    tab["tambon"] = tab.tambon.astype(str)
    geo = json.loads((ROOT / "dashboard" / "provinces.geojson").read_text())
    prov_en = {f["properties"]["ADM1_PCODE"][2:]: f["properties"]["ADM1_EN"] for f in geo["features"]}
    u = json.loads((val / "uncertainty.json").read_text())["a_tambon_intervals"]
    rf = pd.read_csv(val / "resident_factors.csv", index_col=0)
    rf.index = rf.index.astype(str)
    t = tab[["tambon", "ADM3_PCODE", "ADM3_TH", "ADM2_TH", "ADM1_TH", "district", "province"]].copy()
    t["district"], t["province"] = t.district.astype(str), t.province.astype(str)
    t = t.rename(columns={"ADM3_PCODE": "adm3_pcode", "ADM3_TH": "name_th", "ADM2_TH": "district_th", "ADM1_TH": "province_th"})
    t["province_en"] = t.province.map(prov_en)
    cols = []
    for y in (2019, 2024):
        c = pd.read_csv(val / f"tambon_{y}.csv", dtype={"tambon": str}).set_index("tambon")
        d = u[f"district_to_tambon_{y}"]
        # Bangkok is one control zone, so its khwaeng are placed from the city total: take its
        # factor from the city-to-khwaeng test (v1.1, 20 Dec 2026; v1.0 used the district test)
        bkk = u[f"province_to_tambon_{y}"]["production_halfwidth_factor_bangkok"]["90%"]
        f = t.province.map(lambda p: bkk if p == "10" else d["production_halfwidth_factor"]["90%"])
        for layer, col in (("registry", "nhso"), ("ucs", "uc")):
            v = c[col].reindex(t.tambon).to_numpy()
            k = f"{layer}_{y}12"
            t[k], t[k + "_lo90"], t[k + "_hi90"] = v, v / f.to_numpy(), v * f.to_numpy()
            cols += [k, k + "_lo90", k + "_hi90"]
        if y == 2024:
            t["census_adjusted_2025"] = c["nhso"].reindex(t.tambon).to_numpy() * t.province.map(rf.factor).to_numpy()
    cols.append("census_adjusted_2025")
    if t[cols].isna().any().any():
        sys.exit("tambon table: missing values")
    out = REL  # Zenodo keeps files flat: the tables sit beside the grids
    keep = ["adm3_pcode", "name_th", "district_th", "province_th", "province_en"]
    tt = t[keep + cols].copy()
    tt[cols] = tt[cols].round().astype("int64")
    tt.sort_values("adm3_pcode").to_csv(out / "gridpop_tambon.csv", index=False)
    sums = [k for k in cols if not k.endswith(("_lo90", "_hi90"))]
    t["adm2_pcode"], t["adm1_pcode"] = t.adm3_pcode.str[:6], t.adm3_pcode.str[:4]
    for level, by, names in (("district", "adm2_pcode", ["district_th", "province_th", "province_en"]),
                             ("province", "adm1_pcode", ["province_th", "province_en"])):
        g = t.groupby(by).agg({**{n: "first" for n in names}, **{k: "sum" for k in sums}}).reset_index()
        g[sums] = g[sums].round().astype("int64")
        g.to_csv(out / f"gridpop_{level}.csv", index=False)
    (out / "README_tables.txt").write_text(TABLES_README)
    print(f"tables: {len(tt)} tambons, columns {', '.join(cols)}")


def sha256(p):
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    REL.mkdir(exist_ok=True)
    for name, src in GRIDS.items():
        if not src.exists():
            sys.exit(f"missing {src}")
        dst = REL / name
        if not dst.exists() or dst.stat().st_size != src.stat().st_size or sha256(dst) != sha256(src):
            shutil.copy2(src, dst)
    build_tables()
    (REL / "README.txt").write_text(README)
    files =sorted(p for p in REL.rglob("*") if p.is_file() and p.name != "SHA256SUMS.txt")
    (REL / "SHA256SUMS.txt").write_text("".join(f"{sha256(p)}  {p.relative_to(REL)}\n" for p in files))
    total = sum(p.stat().st_size for p in files)
    print(f"release/: {len(files)} files, {total / 1e6:,.0f} MB")


if __name__ == "__main__":
    main()
