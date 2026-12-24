"""Step 0: province totals of the 2025 census from NSO's full report.

Source: National Statistical Office, รายงานสำมะโนประชากรและเคหะ พ.ศ. 2568
ทั่วราชอาณาจักร (The 2025 Population and Housing Census, Whole Kingdom),
first printing 2569 (2026), Table 1 "Population by sex, household by type of
household, region, province and administrative area", PDF pages 140-148.
Census day 1 April 2025; people are counted where they usually live, whether
or not they are in the civil register. There was no 2020 census (postponed
for COVID-19). The preliminary report (July 2026) gives the same national
total but slightly different province counts; this file uses the full report.

The PDF's Thai text layer drops some vowel and tone marks, so provinces are
matched on the English names in the last column. Only province rows are kept
(not the municipal / non-municipal rows, regions or the kingdom), and the
provinces must add up to the kingdom (within rounding: the figures are rounded estimates).

Usage: ../.venv/bin/python 00_census.py
Output: data/gridded_pop/census/census_2025_province.csv
  province, name_en, pop, male, female, pop_private_hh, pop_collective_hh,
  pop_municipal, pop_non_municipal (in and outside municipal areas; empty for
  Bangkok, which the census does not split)
"""
import re

import pandas as pd
import pyogrio

from config import ADM3_SHP, CENSUS_2025

PDF = CENSUS_2025.parent / "nso_census2025_report_whole_kingdom.pdf"
PAGES = range(139, 148)  # zero-based: PDF pages 140-148
ROW = re.compile(r"^\s*(\S.*?)\s+((?:[\d,]+\s+){12})([\d.]+)\s+(.*?)\s*$")
NOT_PROVINCE = ("Total", "Municipal area", "Non-municipal area")
# Census spellings that differ from the boundary layer's
ALIAS = {"Samut Sakon": "Samut Sakhon", "Samut Songkram": "Samut Songkhram", "Sra Kaew": "Sa Kaeo",
         "Naknon Phanom": "Nakhon Phanom", "Phisanulok": "Phitsanulok"}


def norm(name):
    return re.sub(r"[^a-z]", "", name.lower())


def main():
    from pypdf import PdfReader
    reader = PdfReader(PDF)
    text = "\n".join(reader.pages[i].extract_text() for i in PAGES)
    rows, kingdom, current = [], None, None
    for line in text.splitlines():
        m = ROW.match(line)
        if not m:
            continue
        nums = [int(x.replace(",", "")) for x in m.group(2).split()]
        en = m.group(4).strip()
        if en == "Total" and kingdom is None:
            kingdom = nums[0]
        if en in ("Municipal area", "Non-municipal area"):
            # the split rows follow their province (or region) row
            if current is not None:
                key = "pop_municipal" if en == "Municipal area" else "pop_non_municipal"
                current.setdefault(key, nums[0])
            continue
        if en in NOT_PROVINCE or en.endswith("Region"):
            current = None
            continue
        current = {"name_en": ALIAS.get(en, en), "pop": nums[0], "male": nums[1], "female": nums[2],
                   "pop_private_hh": nums[3], "pop_collective_hh": nums[6]}
        rows.append(current)
    df = pd.DataFrame(rows).drop_duplicates("name_en")
    adm = pyogrio.read_dataframe(ADM3_SHP, columns=["ADM1_PCODE", "ADM1_EN"], read_geometry=False).drop_duplicates()
    code = {norm(n): c[2:] for n, c in zip(adm.ADM1_EN, adm.ADM1_PCODE)}
    df["province"] = df.name_en.map(lambda n: code.get(norm(n)))
    missing = df[df.province.isna()]
    assert missing.empty, f"unmatched province names: {missing.name_en.tolist()}"
    assert len(df) == 77, f"{len(df)} provinces parsed"
    # Parts can differ from the total by a person or two: the published figures are
    # rounded estimates
    assert ((df.male + df.female - df["pop"]).abs() <= 2).all(), "males + females != total"
    assert ((df.pop_private_hh + df.pop_collective_hh - df["pop"]).abs() <= 2).all(), "household types != total"
    assert abs(df["pop"].sum() - kingdom) <= 77, f"provinces add to {df['pop'].sum()}, kingdom {kingdom}"
    split = df.pop_municipal.notna()
    assert ((df.pop_municipal + df.pop_non_municipal - df["pop"])[split].abs() <= 2).all(), "area split != total"
    out = df[["province", "name_en", "pop", "male", "female", "pop_private_hh", "pop_collective_hh",
              "pop_municipal", "pop_non_municipal"]]
    out.sort_values("province").to_csv(CENSUS_2025, index=False)
    print(f"77 provinces, total {kingdom:,} -> {CENSUS_2025}")


if __name__ == "__main__":
    main()
