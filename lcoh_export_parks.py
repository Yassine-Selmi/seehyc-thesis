"""Levelised cost of hydrogen (LCOH) of dedicated wind/solar parks in Bulgaria and Romania.

Why did the model not build the export parks? For every model region of BG and RO this
script sizes an off-grid plant (onshore wind + solar + electrolyser) at least cost, with
the SAME weather profiles, costs and efficiency as in the solved network, for a constant
hydrogen output of 1 GW (8.76 TWh/a). Hydrogen storage is free (best case: the pipeline
takes the hydrogen whenever it is produced), so the result is a LOWER bound of the LCOH.
The LCOH is compared with the import price of 137 EUR/MWh used in the model.

Usage: python lcoh_export_parks.py results/seehyc8_6h_seehyc_export
Writes <folder>/analysis/lcoh_export_parks.csv
"""
import logging
import sys
from pathlib import Path

import pandas as pd
import pypsa

logging.disable(logging.INFO)
FOLDER = Path(sys.argv[1] if len(sys.argv) > 1 else "results/seehyc8_6h_seehyc_export")
IMPORT_PRICE = 137.0
KG_PER_MWH = 1000 / 33.33
OUTPUT_MW = 1000.0
pd.set_option("display.width", 200)

n0 = pypsa.Network(str(sorted(FOLDER.glob("elec_s_*.nc"))[0]))
buses = n0.buses.index[n0.buses.index.str.endswith(" H2 RES")]
if buses.empty:
    raise ValueError("No export parks in this network - use a folder ending with _export")
w = n0.snapshot_weightings.generators
rows = []
for bus in buses:
    m = pypsa.Network()
    m.set_snapshots(n0.snapshots)
    m.snapshot_weightings = n0.snapshot_weightings
    m.add("Bus", "el")
    m.add("Bus", "h2")
    gens = n0.generators[n0.generators.bus == bus]
    for g, a in gens.iterrows():
        p_max = n0.generators_t.p_max_pu[g] if g in n0.generators_t.p_max_pu else a.p_max_pu
        m.add("Generator", a.carrier, bus="el", p_nom_extendable=True, p_nom_max=a.p_nom_max,
              capital_cost=a.capital_cost, marginal_cost=a.marginal_cost, p_max_pu=p_max)
    e = n0.links[n0.links.bus0 == bus].iloc[0]
    m.add("Link", "electrolysis", bus0="el", bus1="h2", p_nom_extendable=True,
          efficiency=e.efficiency, capital_cost=e.capital_cost)
    m.add("Store", "h2 buffer (free)", bus="h2", e_nom_extendable=True, e_cyclic=True, capital_cost=0.0)
    m.add("Load", "h2 output", bus="h2", p_set=OUTPUT_MW)
    solver = "gurobi"
    try:
        m.optimize(solver_name=solver)
    except Exception:
        solver = "highs"
        m.optimize(solver_name=solver)
    h2 = OUTPUT_MW * w.sum()
    el_in = (m.links_t.p0["electrolysis"] * w).sum()
    r = dict(node=bus.replace(" H2 RES", ""))
    for carrier in ["solar H2", "onwind H2"]:
        if carrier in m.generators.index:
            r[f"{carrier.split()[0]}_GW"] = m.generators.p_nom_opt[carrier] / 1e3
            r[f"{carrier.split()[0]}_cf"] = m.generators_t.p_max_pu[carrier].mean() \
                if carrier in m.generators_t.p_max_pu else m.generators.p_max_pu[carrier]
    r["electrolyser_GW_el"] = m.links.p_nom_opt["electrolysis"] / 1e3
    r["electrolyser_flh"] = el_in / m.links.p_nom_opt["electrolysis"]
    r["LCOH_EUR_per_MWh"] = m.objective / h2
    r["LCOH_EUR_per_kg"] = r["LCOH_EUR_per_MWh"] / KG_PER_MWH
    r["vs_import_pct"] = 100 * (r["LCOH_EUR_per_MWh"] / IMPORT_PRICE - 1)
    rows.append(r)

t = pd.DataFrame(rows).set_index("node")
out = FOLDER / "analysis"
out.mkdir(exist_ok=True)
t.to_csv(out / "lcoh_export_parks.csv")
print(f"LCOH of dedicated export parks (lower bound, free H2 storage), solver {solver}")
print(f"Costs and profiles from {FOLDER}; import price {IMPORT_PRICE:.0f} EUR/MWh "
      f"({IMPORT_PRICE / KG_PER_MWH:.2f} EUR/kg)\n")
print(t.round(2).to_string())
e = n0.links[n0.links.bus0.isin(buses)].iloc[0]
print(f"\nElectrolyser in the model: {e.capital_cost:,.0f} EUR/(MW_el a), efficiency {e.efficiency:.2f}")
print(f"Saved to {out / 'lcoh_export_parks.csv'}")
