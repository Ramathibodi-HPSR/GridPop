"""Copy the results behind the paper's accuracy and access numbers from output/ to results/ (in git).

  .venv/bin/python scripts/export_results.py

Only errors, shares and national or regional totals leave output/. The script stops if a file
would carry a registry group that is never shown on its own (STP, the pool of other rights, or
the people left unplaced), because a small count could then be found by subtraction.
"""
import json
import re
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "output"
RES = ROOT / "results"
BANNED = {"stp", "other", "unplaced", "pool", "xxx", "moved"}
JSON = {
    "holdout_extra.json": "validation/holdout_extra.json",
    "prediction_intervals.json": "validation/uncertainty.json",
    "covariate_test.json": "validation/covariate_test.json",
    "urbanisation_boundaries.json": "validation/urbanisation_boundaries.json",
    "degree_of_urbanisation_epoch.json": "validation/duc_epoch_check.json",
    "unit_placement.json": "validation/unit_placement.json",
    "census_adjustment.json": "08_summary.json",
}
ANNUAL = ["year", "dopa_total", "province_D_pct", "province_MAPE_pct", "tambons_in_test", "oob_r2", "forest_median_APE", "forest_pct_RMSE",
          "building_count_median_APE", "building_count_pct_RMSE", "total_area_median_APE", "total_area_pct_RMSE", "night_lights_year"]


def tokens(name):
    return set(re.split(r"[^a-z]+", str(name).lower()))


def keys(o):
    if isinstance(o, dict):
        for k, v in o.items():
            yield k
            yield from keys(v)
    elif isinstance(o, list):
        for v in o:
            yield from keys(v)


def check(name, names):
    hit = sorted(k for k in set(names) if BANNED & tokens(k))
    if hit:
        raise SystemExit(f"{name}: {hit} may not be published")


def write_json(name, d):
    check(name, keys(d))
    (RES / name).write_text(json.dumps(d, ensure_ascii=False, indent=1) + "\n", encoding="utf8")


def main():
    RES.mkdir(exist_ok=True)
    s = json.loads((OUT / "validation" / "summary.json").read_text())
    for k in ("V2_2019", "V2_2024"):
        s[k].pop("national_ratio")  # not published here
    write_json("accuracy_summary.json", s)
    for name, src in JSON.items():
        write_json(name, json.loads((OUT / src).read_text()))
    for y in (2019, 2024):
        write_json(f"forest_fit_{y}.json", json.loads((ROOT / "data" / "interim" / f"rf_{y}.json").read_text()))

    acc = pd.read_csv(OUT / "validation" / "access.csv")
    acc.to_csv(RES / "access.csv", index=False)
    reg = pd.read_csv(OUT / "validation" / "access_by_region.csv")
    reg = reg[["network", "layer", "region", "pop", "within_1km_pct", "within_2km_pct", "within_5km_pct"]].round({"pop": 0})
    reg = reg.astype({"pop": int})
    # "Other central, eastern and western provinces" is a region, not a registry group
    reg.to_csv(RES / "access_by_region.csv", index=False)
    ann = pd.read_csv(OUT / "annual" / "annual_summary.csv")[ANNUAL].round(3)
    ann.to_csv(RES / "annual_accuracy.csv", index=False)
    for name, x in (("access.csv", acc), ("access_by_region.csv", reg), ("annual_accuracy.csv", ann)):
        check(name, x.columns)
    print(sorted(p.name for p in RES.iterdir()))


if __name__ == "__main__":
    main()
