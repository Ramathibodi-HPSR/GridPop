"""Write one month of HRH's NHSO registry file (data/pop/nhso/pop.csv, read only) as
data/gridded_pop/nhso_pop_<month>.csv, the format the pipeline reads. 26 Nov 2026.

The HRH file holds every December from 2010 to 2025 with the columns month_no, right_code,
province_code, hospital_code, sex_code, age_no, m_population. Every field is kept as text
(right codes such as 005 keep their zeros). Prints only row counts and totals.

Usage:
  .venv/bin/python scripts/nhso_month_from_hrh.py 201912
  .venv/bin/python scripts/nhso_month_from_hrh.py --check 202412 data/gridded_pop/nhso_pop_2024.csv
  .venv/bin/python scripts/nhso_month_from_hrh.py --outdir data/interim/annual/inputs 201312 201412 ...
    (several months in one pass over the file; used for the annual grids of step 13)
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


def months_rows(months):
    parts = {m: [] for m in months}
    for ch in pd.read_csv(SRC, dtype=str, chunksize=2_000_000, keep_default_na=False):
        for m, g in ch[ch.month_no.isin(months)].groupby("month_no"):
            parts[m].append(g)
    return {m: pd.concat(v, ignore_index=True) for m, v in parts.items() if v}


def describe(d, label):
    m = pd.to_numeric(d.m_population)
    xxx = m[d.right_code == "XXX"].sum()
    print(f"{label}: rows {len(d):,}, registrants {int(m.sum()):,}, right code XXX {int(xxx):,} ({100 * xxx / m.sum():.2f}%)")


def main():
    if "--outdir" in sys.argv:
        i = sys.argv.index("--outdir")
        outdir = ROOT / sys.argv[i + 1]
        outdir.mkdir(parents=True, exist_ok=True)
        months = [a for a in sys.argv[1:] if a not in ("--outdir", sys.argv[i + 1])]
        got = months_rows(months)
        for m in months:
            if m not in got:
                print(f"{m}: not in {SRC.name}")
                continue
            describe(got[m], f"{SRC.name} {m}")
            out = outdir / f"nhso_pop_{m}.csv"
            if out.exists():
                print(f"  {out.name} exists; not overwritten")
                continue
            got[m].to_csv(out, index=False)
        return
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
