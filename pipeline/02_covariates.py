"""Step 2: covariates for every settled cell.

Covariates (all on the 3" grid, read at settled cells only):
  bcount, barea, bsize        Google buildings in the cell: count, footprint
                              area (m2), mean footprint size (WorldPop PIB v1.1)
  barea_5, barea_21           footprint area in the 5x5 (~0.5 km) and 21x21
                              (~2 km) window around the cell, as cell means
  bcount_5                    building count in the 5x5 window, as cell mean
  road_km_5, major_km_5       OSM road length in the 5x5 window (all motor
                              roads; secondary and faster)
  d_road_m, d_major_m         distance to the nearest road point (m)
  duc_*                       share of the tambon in each GHSL Degree of
                              Urbanisation class (GADM tambons, file DUC)
Optional, when the GHSL 100 m layers are in data/gridded_pop/ghsl/:
  ghsl_built, ghsl_nres, ghsl_height

Output: data/interim/covariates.parquet (one row per settled cell, same order
as settled.parquet).
"""
import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from rasterio.features import rasterize
from scipy.ndimage import uniform_filter
from scipy.spatial import cKDTree

from config import DUC_SHP, GRID_TIF, INTERIM, PIB_AREA, PIB_COUNT, RAW, ROAD_EDGES, ROAD_NODES, EARTH_RADIUS_M

# GHSL Degree of Urbanisation level-2 classes: urban centre, dense urban cluster,
# semi-dense urban cluster, suburban, rural cluster, low and very low density rural
DUC_COLS = ["UCentre_sh", "DUC_share", "SDUC_share", "SUrb_share", "RC_share", "LDR_share", "VLDR_share"]
# Assumed speeds written by PC-Map's road graph (km/h): >= 50 is secondary or faster,
# >= 15 is any motor road (service and track included, footpaths at 5 left out)
MAJOR_KMH, MOTOR_KMH = 50, 15
STEP_KM = 0.1


def read_band(path, shape):
    with rasterio.open(path) as src:
        a = src.read(1).astype("float32")
        if src.nodata is not None:
            a[a == src.nodata] = 0
    assert a.shape == shape
    return np.nan_to_num(a, nan=0.0)


def unit_xyz(lon, lat):
    lon, lat = np.radians(lon), np.radians(lat)
    return np.column_stack([np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)])


def road_points():
    """Points every 100 m along every OSM edge, with the length each stands for."""
    nodes = pd.read_parquet(ROAD_NODES)
    e = pd.read_parquet(ROAD_EDGES)
    e = e[e.km > 0]
    speed = e.km / (e.minutes / 60)
    e = e[speed >= MOTOR_KMH]
    major = (speed[speed >= MOTOR_KMH] >= MAJOR_KMH).to_numpy()
    lon, lat = nodes.lon.to_numpy(), nodes.lat.to_numpy()
    u, v, km = e.u.to_numpy(), e.v.to_numpy(), e.km.to_numpy()
    n = np.maximum(1, np.ceil(km / STEP_KM).astype(int))
    rep = np.repeat(np.arange(len(e)), n)
    frac = (np.arange(n.sum()) - np.repeat(np.cumsum(n) - n, n) + 0.5) / np.repeat(n, n)
    plon = lon[u[rep]] + frac * (lon[v[rep]] - lon[u[rep]])
    plat = lat[u[rep]] + frac * (lat[v[rep]] - lat[u[rep]])
    return plon, plat, (km / n)[rep], major[rep]


def main():
    with rasterio.open(GRID_TIF) as src:
        T, shape = src.transform, (src.height, src.width)
    W = shape[1]
    settled = pd.read_parquet(INTERIM / "settled.parquet")
    cell = settled.cell.to_numpy()
    r, c = cell // W, cell % W
    lon = T.c + (c + 0.5) * T.a
    lat = T.f + (r + 0.5) * T.e
    cov = {}

    bcount = read_band(PIB_COUNT, shape)
    barea = read_band(PIB_AREA, shape)
    cov["bcount"] = bcount.ravel()[cell]
    cov["barea"] = barea.ravel()[cell]
    cov["bsize"] = cov["barea"] / np.maximum(cov["bcount"], 1)
    cov["barea_5"] = uniform_filter(barea, size=5, mode="constant").ravel()[cell]
    cov["barea_21"] = uniform_filter(barea, size=21, mode="constant").ravel()[cell]
    cov["bcount_5"] = uniform_filter(bcount, size=5, mode="constant").ravel()[cell]
    del bcount, barea

    # Roads
    plon, plat, pkm, pmajor = road_points()
    pr = np.floor((plat - T.f) / T.e).astype(np.int64)
    pc = np.floor((plon - T.c) / T.a).astype(np.int64)
    ok = (pr >= 0) & (pr < shape[0]) & (pc >= 0) & (pc < shape[1])
    flat = pr[ok] * W + pc[ok]
    for name, sel in [("road_km", np.ones(ok.sum(), bool)), ("major_km", pmajor[ok])]:
        g = np.bincount(flat[sel], weights=pkm[ok][sel], minlength=shape[0] * W).astype("float32").reshape(shape)
        cov[f"{name}_5"] = uniform_filter(g, size=5, mode="constant").ravel()[cell]
        del g
    q = unit_xyz(lon, lat)
    for name, sel in [("d_road_m", np.ones(len(plon), bool)), ("d_major_m", pmajor)]:
        tree = cKDTree(unit_xyz(plon[sel], plat[sel]))
        d, _ = tree.query(q, k=1, workers=-1)
        cov[name] = (2 * np.arcsin(np.minimum(d / 2, 1)) * EARTH_RADIUS_M).astype("float32")
        del tree
    del plon, plat, pkm, pmajor

    # Degree of Urbanisation shares of the (GADM) tambon the cell falls in
    duc = gpd.read_file(DUC_SHP)
    if duc.crs is None:
        duc = duc.set_crs("EPSG:4326")
    duc = duc.reset_index(drop=True)
    gidx = rasterize(zip(duc.geometry, duc.index + 1), out_shape=shape, transform=T,
                     fill=0, all_touched=False, dtype="int32").ravel()[cell]
    shares = duc[DUC_COLS].fillna(0).to_numpy("float32")
    shares = np.vstack([np.full((1, len(DUC_COLS)), np.nan, "float32"), shares])
    for k, col in enumerate(DUC_COLS):
        cov["duc_" + col.split("_")[0].lower()] = shares[gidx, k]

    # Optional GHSL layers, used only if present and already on this grid
    ghsl = RAW / "ghsl"
    for name in ["ghsl_built", "ghsl_nres", "ghsl_height"]:
        p = ghsl / f"{name}_3s.tif"
        if p.exists():
            cov[name] = read_band(p, shape).ravel()[cell]

    df = pd.DataFrame({k: np.asarray(v, dtype="float32") for k, v in cov.items()})
    df.to_parquet(INTERIM / "covariates.parquet")
    print(df.describe().T.round(2).to_string())
    print("missing DUC share:", df.filter(like="duc_").isna().any(axis=1).mean().round(4))


if __name__ == "__main__":
    main()
