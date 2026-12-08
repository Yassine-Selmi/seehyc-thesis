"""Build the national 2030 capacity limits (CCL) for wind and solar.

Input: data/seehyc/res_targets_2030.csv (Ember 2026, from the final NECPs / national laws)
Output: data/seehyc/agg_p_nom_minmax_2030.csv in the PyPSA-Earth format (MW, upper limits only)

The CCL constraint of PyPSA-Earth limits the TOTAL capacity per country and carrier
(config: include_existing: false). Model carriers and how the targets are mapped:
  solar       = PV target minus rooftop PV (rooftop is kept at today's capacity, see
                keep_existing_renewables.py)
  onwind      = onshore wind target
  offwind-ac/dc: one offshore target per country. Countries with offshore wind today (DE):
                offwind-ac keeps today's AC-connected capacity, new capacity is offwind-dc.
                Countries without offshore wind today (GR, BG): the target is AC (near shore),
                offwind-dc = 0. Countries without an offshore target: no offshore wind.
If a limit is below today's capacity (lower limit p_nom_min), it is raised to today's capacity.

Run from the pypsa-earth folder AFTER keep_existing_renewables.py:  python build_ccl_limits.py
"""
import os

import pandas as pd
import pypsa

SOPTS = os.environ.get("SOPTS", "6h")
NETWORK = f"results/seehyc8/prenetworks/elec_s_25_ec_lcopt_Co2L0.45-CCL-3h_{SOPTS}_2030_0.07_export.nc"
TARGETS = "data/seehyc/res_targets_2030.csv"
OUT = "data/seehyc/agg_p_nom_minmax_2030.csv"
YEAR = "2030"

pd.set_option("display.width", 200)
t = pd.read_csv(TARGETS, comment="#").set_index("country") * 1e3          # GW -> MW
n = pypsa.Network(NETWORK)
g = n.generators.assign(country=n.generators.bus.map(n.buses.country))
existing = g.groupby(["country", "carrier"]).p_nom_min.sum()
present = set(g[g.p_nom_extendable].groupby(["country", "carrier"]).size().index)


def ex(c, carrier):
    return float(existing.get((c, carrier), 0.0))


rows = []
for c in t.index:
    lim = {"solar": t.loc[c, "solar_GW"] - ex(c, "solar rooftop"), "onwind": t.loc[c, "onwind_GW"]}
    off = t.loc[c, "offwind_GW"]
    if ex(c, "offwind-ac") + ex(c, "offwind-dc") > 0:
        lim["offwind-ac"] = ex(c, "offwind-ac")
        lim["offwind-dc"] = off - ex(c, "offwind-ac")
    else:
        lim["offwind-ac"], lim["offwind-dc"] = off, 0.0
    for carrier, mx in lim.items():
        if (c, carrier) not in present:
            continue
        today = ex(c, carrier)
        rows.append(dict(country=c, carrier=carrier, today_MW=today, target_MW=mx,
                         max_MW=max(mx, today * 1.005 + 5), raised=mx < today))

r = pd.DataFrame(rows).set_index(["country", "carrier"])
out = pd.DataFrame({(YEAR, "min"): 0.0, (YEAR, "max"): r.max_MW.round(1)})   # min 0: lower limits come from p_nom_min
out.columns = pd.MultiIndex.from_tuples(out.columns)
out.to_csv(OUT)

print(f"Capacity limits written to {OUT} (from {TARGETS}, existing capacity from {NETWORK})\n")
print((r[["today_MW", "max_MW"]] / 1e3).rename(columns=lambda x: x.replace("_MW", "_GW"))
      .assign(raised=r.raised).round(2).to_string())
if r.raised.any():
    print("\nNote: 'raised' = target below today's capacity, limit set to today's capacity.")
