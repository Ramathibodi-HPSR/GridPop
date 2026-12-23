"""Where a facility without a usable coordinate goes (23 Dec 2026).

PC-Map's facility list (scripts/v2/11_facilities.py) keeps a registry coordinate
only if it lies within 2 km of the unit's registered tambon. Units that fail in
both registry snapshots sit there at the tambon's (or district's) centre of
population on WorldPop 2020. WorldPop 2020 is one of the layers compared in step 6,
so that rule places these units where that layer puts people and raises its share.

Here those units go to the mean location of the buildings in their tambon
(building counts of the settled cells as weights), or in their district when the
boundary layer has no such tambon. No population layer is involved. Units with a
registry coordinate are untouched. Step 16 compares this rule with the others.
"""
import numpy as np
import pandas as pd


def has_registry_xy(f):
    """True where lon/lat come from the registry, not from a centre of population."""
    return f.xy_source.str.startswith("registry").fillna(False)


def centres(weight, lon, lat, idx, tambons):
    """Weighted mean location per tambon and per district (6- and 4-digit codes)."""
    code = tambons.set_index("idx").tambon.astype(str)
    d = pd.DataFrame({"t": code.reindex(idx).to_numpy(), "w": weight, "x": weight * lon, "y": weight * lat})
    d = d.groupby("t")[["w", "x", "y"]].sum()
    out = {}
    for n in (6, 4):
        g = d.groupby(d.index.str[:n]).sum()
        g = g[g.w > 0]
        out[n] = pd.DataFrame({"lon": g.x / g.w, "lat": g.y / g.w})
    return out


def place(f, cen):
    """Copy of the facility table with the units that lack a registry coordinate moved to cen."""
    f = f.copy()
    code = f.catm6.astype(str).str.replace(r"\.0$", "", regex=True).str.zfill(6)
    todo = ~has_registry_xy(f)
    done = pd.Series(False, index=f.index)
    for n in (6, 4):
        k = code.str[:n]
        ok = todo & ~done & k.isin(cen[n].index)
        f.loc[ok, "lon"] = cen[n].lon.reindex(k[ok]).to_numpy()
        f.loc[ok, "lat"] = cen[n].lat.reindex(k[ok]).to_numpy()
        f.loc[ok, "xy_source"] = "building_centre_" + ("tambon" if n == 6 else "district")
        done |= ok
    assert not (todo & ~done).any(), int((todo & ~done).sum())
    return f


def building_centres(settled, tambons, bcount, lon, lat):
    return centres(np.asarray(bcount, float), lon, lat, settled.idx.to_numpy(), tambons)
