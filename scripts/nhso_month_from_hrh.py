"""Write one month of HRH's NHSO registry file (data/pop/nhso/pop.csv, read only) as
data/gridded_pop/nhso_pop_<month>.csv, the format the pipeline reads. 26 Nov 2026.

The HRH file holds every December from 2010 to 2025 with the columns month_no, right_code,
province_code, hospital_code, sex_code, age_no, m_population. Every field is kept as text
(right codes such as 005 keep their zeros). Prints only row counts and totals.

Usage:
  .venv/bin/python scripts/nhso_month_from_hrh.py 201912
  .venv/bin/python scripts/nhso_month_from_hrh.py --check 202412 data/gridded_pop/nhso_pop_2024.csv
"""
import os
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SRC = Path(os.environ.get("HPSR_DIR", ROOT.parent)) / "HRH" / "data" / "pop" / "nhso" / "pop.csv"


def month_rows(month):
    parts = [ch[ch.month_no == month] for ch in pd.read_csv(SRC, dtype=str, chunksize=2_000_000, keep_default_na=False)]
    return pd.concat(parts, ignore_index=True)


def describe(d, label):
    m = pd.to_numeric(d.m_population)
    xxx = m[d.right_code == "XXX"].sum()
    print(f"{label}: rows {len(d):,}, registrants {int(m.sum()):,}, right code XXX {int(xxx):,} ({100 * xxx / m.sum():.2f}%)")


def main():
    args = [a for a in sys.argv[1:] if a != "--check"]
    month = args[0]
    d = month_rows(month)
    describe(d, f"{SRC.name} {month}")
    if "--check" in sys.argv:
        e = pd.read_csv(ROOT / args[1], dtype=str, keep_default_na=False)
        describe(e, args[1])
        cols = list(e.columns)
        same = d[cols].sort_values(cols).reset_index(drop=True).equals(e[cols].sort_values(cols).reset_index(drop=True))
        print(f"  identical row sets: {same}")
        return
    out = ROOT / "data" / "gridded_pop" / f"nhso_pop_{month}.csv"
    if out.exists():
        sys.exit(f"{out.name} exists; not overwritten")
    d.to_csv(out, index=False)
    print(f"  wrote {out.name}")


if __name__ == "__main__":
    main()
