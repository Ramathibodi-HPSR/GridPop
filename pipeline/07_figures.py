"""Step 7: figures for the paper, from the pipeline's aggregate outputs.

Maps show 30" blocks (about 1 km) or districts, never the 3" cells.
Palette: slots 1-3 (blue, orange, aqua; all-pairs validated)
and the blue-red diverging pair with a gray midpoint; every series also has its
own marker, so the figures read in grayscale print.

Output: output/figures/*.png (300 dpi) and the same figures as vector *.pdf with embedded fonts
"""
import json

import geopandas as gpd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import pyogrio
import rasterio
from matplotlib.colors import LinearSegmentedColormap, LogNorm, TwoSlopeNorm

from config import ADM3_SHP, EARLY, GRID_TIF, INTERIM, OUT

FIG = OUT / "figures"
VAL = OUT / "validation"
BLUE, ORANGE, AQUA, GRAY, INK, MUTED = "#2a78d6", "#eb6834", "#1baf7a", "#8a8985", "#0b0b0b", "#52514e"
SEQ = LinearSegmentedColormap.from_list("seq", ["#cde2fb", "#86b6ef", "#3987e5", "#1c5cab", "#0d366b"])
DIV = LinearSegmentedColormap.from_list("div", ["#1c5cab", "#86b6ef", "#f0efec", "#f0a3a2", "#c23b3a"])
plt.rcParams.update({
    "font.family": "STIXGeneral", "mathtext.fontset": "stix", "font.size": 10,
    "axes.edgecolor": MUTED, "axes.labelcolor": INK, "xtick.color": MUTED, "ytick.color": MUTED,
    "axes.spines.top": False, "axes.spines.right": False, "axes.linewidth": 0.6,
    "xtick.major.width": 0.6, "ytick.major.width": 0.6, "axes.grid": True, "grid.color": "#e4e3df",
    "grid.linewidth": 0.5, "axes.axisbelow": True, "legend.frameon": False, "savefig.dpi": 300, "pdf.fonttype": 42,
})
BLOCK = 10
BKK_BOX = (100.25, 100.95, 13.45, 14.10)  # lon min, lon max, lat min, lat max


def save(fig, name):
    fig.savefig(FIG / f"{name}.png", bbox_inches="tight", facecolor="white")
    fig.savefig(FIG / f"{name}.pdf", bbox_inches="tight", facecolor="white", dpi=600,
                metadata={"Creator": None, "Producer": None, "CreationDate": None})
    plt.close(fig)


def blocks(values, cells, shape):
    """Sum cell values into 30" blocks; returns the block grid (persons)."""
    H, W = shape
    bh, bw = -(-H // BLOCK), -(-W // BLOCK)
    b = (cells // W // BLOCK) * bw + (cells % W) // BLOCK
    g = np.bincount(b, weights=values, minlength=bh * bw).reshape(bh, bw)
    return g


def geo():
    t = gpd.read_parquet(INTERIM / "tambons_geo.parquet")
    d = t.dissolve(by="district", as_index=False)
    p = t.dissolve(by="province", as_index=False)
    d["geometry"] = d.geometry.simplify(0.003)
    p["geometry"] = p.geometry.simplify(0.003)
    return d, p


def main():
    FIG.mkdir(parents=True, exist_ok=True)
    with rasterio.open(GRID_TIF) as src:
        T, shape = src.transform, (src.height, src.width)
    settled = pd.read_parquet(INTERIM / "settled.parquet")
    cells = settled.cell.to_numpy()
    a = pd.read_parquet(INTERIM / "alloc_2024.parquet")
    dist, prov = geo()
    ext = (T.c, T.c + shape[1] * T.a, T.f + shape[0] * T.e, T.f)

    # fig1_map_2024: the 2024 grid (all rights), persons per km2 in 30" blocks, with Bangkok
    g = blocks((a.uc + a.stp + a.other).to_numpy(), cells, shape)
    km2 = (BLOCK * 0.0925) ** 2  # ~0.86 km2 per 30" block at Thai latitudes
    dens = np.where(g > 0, g / km2, np.nan)
    fig, axes = plt.subplots(1, 2, figsize=(6.6, 5.2), gridspec_kw={"width_ratios": [1.0, 1.15]})
    for ax, box in zip(axes, [None, BKK_BOX]):
        im = ax.imshow(dens, extent=(ext[0], ext[0] + dens.shape[1] * BLOCK * T.a,
                                     ext[3] + dens.shape[0] * BLOCK * T.e, ext[3]),
                       cmap=SEQ, norm=LogNorm(vmin=10, vmax=30000), interpolation="nearest")
        prov.boundary.plot(ax=ax, color=GRAY, linewidth=0.25 if box is None else 0.6)
        ax.set_axis_off()
        if box:
            ax.set_xlim(box[0], box[1])
            ax.set_ylim(box[2], box[3])
            ax.set_title("(b) Bangkok and vicinity", fontsize=10, loc="left")
        else:
            ax.set_xlim(97.3, 105.7)
            ax.set_ylim(5.6, 20.5)
            ax.set_title("(a) Thailand", fontsize=10, loc="left")
            x0, x1, y0, y1 = BKK_BOX
            ax.plot([x0, x1, x1, x0, x0], [y0, y0, y1, y1, y0], color=INK, lw=0.6)
    cb = fig.colorbar(im, ax=axes, orientation="horizontal", fraction=0.04, pad=0.02, aspect=40)
    cb.set_label("Registered persons per km$^2$ (NHSO, December 2024, 1 km blocks)")
    cb.outline.set_linewidth(0.4)
    save(fig, "fig1_map_2024")

    # fig2_provinces: province totals against the 2025 census when present, else against DOPA
    p24 = pd.read_csv(VAL / "province_2024.csv", dtype={"tambon": str}).set_index("tambon")
    ref = "census" if "census" in p24 else "dopa"
    cols = [c for c in ["nhso", "dopa", "worldpop"] if c in p24 and c != ref]
    diff = pd.DataFrame({c: 100 * (p24[c] / p24[ref] - 1) for c in cols})
    order = diff[cols[0]].sort_values().index
    adm = pyogrio.read_dataframe(ADM3_SHP, columns=["ADM1_PCODE", "ADM1_EN"], read_geometry=False)
    names = dict(zip(adm.ADM1_PCODE.str[2:], adm.ADM1_EN))
    label = {"nhso": "NHSO registry (Dec 2024)", "dopa": "DOPA civil register (Dec 2024)", "worldpop": "WorldPop 2025"}
    fig, ax = plt.subplots(figsize=(6.4, 9.0))
    y = np.arange(len(order))
    for c, col, m in zip(cols, [BLUE, ORANGE, AQUA], ["o", "s", "^"]):
        ax.scatter(diff.loc[order, c], y, s=14, color=col, marker=m, label=label[c], zorder=3)
    ax.axvline(0, color=MUTED, lw=0.8)
    ax.set_yticks(y, [names.get(i, i) for i in order], fontsize=6.5)
    ax.set_xlabel(f"Difference from the {'2025 census' if ref == 'census' else 'DOPA count'} (%)")
    ax.legend(loc="upper right", fontsize=8)
    save(fig, "fig2_provinces")

    # fig3_holdout: hold-out test, district totals spread to tambons (DOPA, early year).
    # Errors are computed from the tambon table, not read from summary.json,
    # whose two-decimal values can round the wrong way at one decimal
    # Row names as in Table 3 of the paper
    show = [("areal", "Total area"), ("settled_area", "Settled area"), ("worldpop_2020", "WorldPop 2020, rescaled"),
            ("building_area", "Footprint area"), ("building_count", "Building count"),
            ("rf_density_province_cv", "Random forest, people per settled km²"),
            ("rf_per_area_province_cv", "Random forest, people per m² of footprint"),
            ("rf_per_building_province_cv", "Random forest, people per building")]
    t3 = pd.read_csv(VAL / f"v3_tambon_{EARLY}.csv")
    obs3 = t3.dopa.to_numpy()
    s = {}
    for k, _ in show:
        e = np.nan_to_num(t3[k].to_numpy()) - obs3
        s[k] = {"median_APE": float(np.median(np.abs(e) / np.maximum(obs3, 1)) * 100),
                "pct_RMSE": float(np.sqrt((e ** 2).mean()) / obs3.mean() * 100)}
    fig, axes = plt.subplots(1, 2, figsize=(6.6, 2.9), sharey=True)
    yy = np.arange(len(show))
    for ax, key, lab in zip(axes, ["median_APE", "pct_RMSE"], ["(a) Median absolute error (%)", "(b) RMSE (% of mean)"]):
        vals = [s[k][key] for k, _ in show]
        ax.hlines(yy, 0, vals, color="#e1e0d9", lw=2)
        ax.scatter(vals, yy, color=[BLUE if k == "rf_per_building_province_cv" else (ORANGE if k == "worldpop_2020" else GRAY)
                                    for k, _ in show], s=22, zorder=3)
        for v, yv in zip(vals, yy):
            ax.text(v + max(vals) * 0.02, yv, f"{v:.1f}", va="center", fontsize=8, color=INK)
        ax.set_title(lab, fontsize=10, loc="left")
        ax.set_xlim(0, max(vals) * 1.18)
        ax.grid(axis="y", visible=False)
    axes[0].set_yticks(yy, [l for _, l in show], fontsize=8.5)
    save(fig, "fig3_holdout")

    # fig4_registers_and_residents: (a) where the insurance register moves people relative to the civil
    # register (UC and STP per DOPA resident, against the province); (b) where neither
    # register sees residents (census against the registry layer), by province
    z = pd.read_csv(VAL / "zones_2024.csv", dtype={"Unnamed: 0": str}).rename(columns={"Unnamed: 0": "zone"})
    zone_of = pd.read_parquet(INTERIM / "zones.parquet")
    zone_of = zone_of[zone_of.year == 2024].set_index("district").zone
    dd = dist.assign(zone=zone_of.reindex(dist.district).to_numpy())
    zg = dd.dissolve(by="zone", as_index=False).merge(z, on="zone", how="left")
    zg["pct"] = 100 * (zg.ratio_vs_province - 1)
    fac = pd.read_csv(VAL / "resident_factors.csv", dtype={"Unnamed: 0": str}).rename(columns={"Unnamed: 0": "province"})
    gg = prov.merge(fac, on="province", how="left")
    gg["pct"] = 100 * (gg.factor - 1)
    fig, axes = plt.subplots(1, 2, figsize=(6.6, 5.6))
    for ax, g, lim, title, lab in [
            (axes[0], zg, 30, "(a) NHSO registry against civil register",
             "UCS and STP registrants per person in the civil register,\n% above or below the province"),
            (axes[1], gg, 60, "(b) Residents against registrants",
             "2025 census against NHSO registry,\n% difference by province")]:
        norm = TwoSlopeNorm(vmin=-lim, vcenter=0, vmax=lim)
        g.plot(column="pct", ax=ax, cmap=DIV, norm=norm, linewidth=0)
        prov.boundary.plot(ax=ax, color=GRAY, linewidth=0.3)
        ax.set_axis_off()
        ax.set_title(title, fontsize=9.5, loc="left")
        sm = plt.cm.ScalarMappable(cmap=DIV, norm=norm)
        cb = fig.colorbar(sm, ax=ax, orientation="horizontal", fraction=0.05, pad=0.01, aspect=25, extend="both")
        cb.set_label(lab, fontsize=8)
        cb.ax.tick_params(labelsize=8)
        cb.outline.set_linewidth(0.4)
    save(fig, "fig4_registers_and_residents")

    # fig5_access_curves (not in the paper): access curves under each population layer (class P network, 2026)
    c = pd.read_csv(VAL / "access_curves.csv")
    c = c[c.network == "class_P"]
    fig, ax = plt.subplots(figsize=(6.0, 3.2))
    for layer, col, ls, lab in [("worldpop_2020", GRAY, ":", "WorldPop 2020 (layer of the national access map)"),
                                ("worldpop_2025", ORANGE, "--", "WorldPop 2025"),
                                ("gridpop_all_2024", BLUE, "-", "Registry layer, December 2024"),
                                ("gridpop_resident_2025", AQUA, "-.", "Census-adjusted layer, April 2025")]:
        cc = c[c.layer == layer]
        ax.plot(cc.km, cc.within_pct, color=col, ls=ls, lw=1.8, label=lab)
    ax.set_xlim(0, 6)
    ax.set_ylim(0, 100)
    ax.set_xlabel("Straight-line distance to the nearest class P unit (km)")
    ax.set_ylabel("Population within distance (%)")
    ax.legend(fontsize=8, loc="lower right")
    save(fig, "fig5_access_curves")
    print(sorted(p.name for p in FIG.glob("*.png")))


if __name__ == "__main__":
    main()
