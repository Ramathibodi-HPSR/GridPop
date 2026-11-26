"""Write a DOPA registered-population CSV (the format of data/gridded_pop/dopa_pop_<year>.csv)
from HRH's year-end workbook data/pop/grand/pop_<year>.xlsx (read only). 26 Nov 2026.

The workbooks and the CSVs come from the same DOPA statistics (stat.bora.dopa.go.th): one row
for the kingdom, each province, each registry office and each tambon under its office (lower
codes 0 on the total, province and office rows), with males, females, total and houses
(จำนวนบ้าน (หลังคาเรือน)). The CSV keeps the Thai header, a UTF-8 byte-order mark and numbers
with thousands separators.

Checked on 26 Nov 2026 with --check: for 2020 and 2024 every workbook row equals the CSV's
row (11,376 and 11,379 rows); the CSVs hold four more registry-office subtotal rows
(Thanyaburi, Ko Sichang, Wiang Nong Long, Ko Samui; tambon code 0), which no step reads.

Usage:
  .venv/bin/python scripts/dopa_csv_from_workbook.py 2019            # writes dopa_pop_2019.csv
  .venv/bin/python scripts/dopa_csv_from_workbook.py --check 2024    # compares with the existing CSV
  .venv/bin/python scripts/dopa_csv_from_workbook.py --outdir data/interim/annual/inputs 2013 2014 ...
"""
import csv
import io
import os
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
HRH = Path(os.environ.get("HPSR_DIR", ROOT.parent)) / "HRH" / "data" / "pop" / "grand"
RAW = ROOT / "data" / "gridded_pop"
COLS = ["ym", "prov_id", "prov", "office_id", "office", "tam_id", "tam", "vil_id", "vil", "male", "female", "total", "hh"]
NUM = ["male", "female", "total", "hh"]


def workbook_rows(year):
    x = pd.read_excel(HRH / f"pop_{year}.xlsx", dtype=str, keep_default_na=False)
    header = list(x.columns)
    x.columns = COLS
    for c in NUM:
        x[c] = pd.to_numeric(x[c].str.replace(",", ""))
    return header, x


def tambon_table(d):
    t = d[d.tam_id != "0"].copy()
    for c in NUM:
        t[c] = pd.to_numeric(t[c].astype(str).str.replace(",", ""))
    return t.groupby("tam_id")[NUM].sum()


def to_csv_text(header, x):
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(header)
    for r in x.itertuples(index=False):
        w.writerow([*r[:9], *(f"{int(v):,}" for v in r[9:])])
    return buf.getvalue()


def main():
    if "--outdir" in sys.argv:
        i = sys.argv.index("--outdir")
        outdir = ROOT / sys.argv[i + 1]
        outdir.mkdir(parents=True, exist_ok=True)
        for year in [int(a) for a in sys.argv[1:] if a not in ("--outdir", sys.argv[i + 1])]:
            header, x = workbook_rows(year)
            t = tambon_table(x)
            national = x.loc[x.prov_id == "0", "total"].iloc[0]
            assert t.total.sum() == national, f"{year}: tambon rows do not add up to the national total"
            print(f"{year}: {len(x)} rows, {len(t)} tambon codes, registered {int(national):,}, houses {int(t.hh.sum()):,}")
            out = outdir / f"dopa_pop_{year}.csv"
            if out.exists():
                print(f"  {out.name} exists; not overwritten")
                continue
            out.write_text(to_csv_text(header, x), encoding="utf-8-sig")
        return
    check = "--check" in sys.argv
    year = int([a for a in sys.argv[1:] if a != "--check"][0])
    header, x = workbook_rows(year)
    t = tambon_table(x)
    national = x.loc[x.prov_id == "0", "total"].iloc[0]
    assert t.total.sum() == national, "tambon rows do not add up to the national total"
    print(f"{year}: {len(x)} rows, {len(t)} tambon codes, registered {int(national):,}, houses {int(t.hh.sum()):,}")
    out = RAW / f"dopa_pop_{year}.csv"
    if check:
        c = pd.read_csv(out, dtype=str, keep_default_na=False)
        c.columns = COLS
        tc = tambon_table(c)
        print(f"  existing {out.name}: {len(c)} rows; tambon tables equal: {t.equals(tc.reindex(t.index)) and len(t) == len(tc)}")
        key = ["prov_id", "office_id", "tam_id"]
        cc = c.assign(**{k: pd.to_numeric(c[k].str.replace(",", "")) for k in NUM})
        m = cc.merge(x, on=key, how="outer", suffixes=("_csv", "_wb"), indicator=True)
        both = m[m._merge == "both"]
        print(f"  rows in both {len(both)}, only in CSV {int((m._merge == 'left_only').sum())}, only in workbook "
              f"{int((m._merge == 'right_only').sum())}; differing values in shared rows "
              f"{int(sum((both[k + '_csv'] != both[k + '_wb']).sum() for k in NUM))}")
        return
    if out.exists():
        sys.exit(f"{out.name} exists; not overwritten")
    out.write_text(to_csv_text(header, x), encoding="utf-8-sig")
    print(f"  wrote {out.name}")


if __name__ == "__main__":
    main()
