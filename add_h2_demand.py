"""Hydrogen demand, import option and backstop for the 8-country SEEHyC model (seehyc8).

1) Demand: 2030 hydrogen demand per country from ENTSOG, TYNDP 2024 Hydrogen
   Infrastructure Gaps Identification report, Table 8 (2030, PCI/PMI level,
   reference weather year), as a constant load. PyPSA-Earth has almost no hydrogen
   demand of its own (UN statistics count today's grey hydrogen as natural gas).
   Countries with several model regions (BG, RO, DE ...) get their demand split by
   the share of each region in the national electricity demand.
2) Import option: Germany and Austria can import hydrogen from outside the model
   ("other routes", e.g. North Africa via Italy, North Sea, ship imports) at
   137 EUR/MWh (4.56 EUR/kg), pipeline import from North Africa / Spain in 2030,
   Fraunhofer ISE for H2Global (2023). Placed at the main node of each country.
3) Backstop: "H2 unserved" at every hydrogen node at 1000 EUR/MWh, so the model
   stays feasible. It should be zero in the results (checked in the analysis).
4) PyPSA-Earth's own hydrogen uses (fuel-cell vehicles, H2 for shipping, ammonia demand
   served by Haber-Bosch) are set to zero: the TYNDP figure is the total demand.
5) The default hydrogen export via ports is set to zero, and SMR / SMR CC are
   blocked if they exist (green hydrogen only, see config production_technologies).

Run from the pypsa-earth folder AFTER add_corridor.py:  python add_h2_demand.py
Resolution: SOPTS=3h python add_h2_demand.py   (default 6h)
"""
import os

import pandas as pd
import pypsa

SOPTS = os.environ.get("SOPTS", "6h")
NETWORK = f"results/seehyc8/prenetworks/elec_s_25_ec_lcopt_Co2L0.45-CCL-3h_{SOPTS}_2030_0.07_export.nc"
DEMAND = "data/seehyc/h2_demand_2030.csv"
CARRIER = "H2 demand TYNDP"
IMPORT_CARRIER = "H2 import (other routes)"
IMPORT_COUNTRIES = ["DE", "AT"]
IMPORT_PRICE = float(os.environ.get("IMPORT_PRICE", 137.0))   # EUR/MWh_H2 (LHV), Fraunhofer ISE / H2Global 2023: pipeline 137, ship 171
BACKSTOP_CARRIER = "H2 unserved"
BACKSTOP_PRICE = 1000.0       # EUR/MWh_H2, value of lost load for hydrogen (model parameter)
REMOVE_EXPORT = True
FOSSIL_H2 = ["SMR", "SMR CC"]
MODEL_H2_LOADS = ["land transport fuel cell", "H2 for shipping", "NH3"]   # replaced by the TYNDP demand

pd.set_option("display.width", 200)
demand = pd.read_csv(DEMAND, comment="#").set_index("country").h2_demand_2030_GWh
GCV_TO_LHV = 1.176               # ENTSOG TYNDP 2024 H2 IGI report, p. 18 (NCV -> GCV factor)
demand = demand / GCV_TO_LHV     # TYNDP values are GCV, the model works with LHV
n = pypsa.Network(NETWORK)
add_many = n.madd if hasattr(n, "madd") else n.add
remove = n.mremove if hasattr(n, "mremove") else n.remove

# ---------------------------------------------------------------- hydrogen nodes and their share
location = n.buses.get("location", pd.Series("", index=n.buses.index)).fillna("")
country = n.buses.country.where(n.buses.country != "", location.map(n.buses.country))
elec_bus = location.where(location != "", n.buses.index.to_series())
ac_buses = set(n.buses.index[n.buses.carrier == "AC"])
prefix = n.buses.index.to_series().str.split(" ").str[:2].str.join(" ")    # "RO0 0 low voltage" -> "RO0 0"
elec_bus = elec_bus.where(elec_bus.isin(ac_buses) | ~prefix.isin(ac_buses), prefix)
h2 = pd.DataFrame(index=n.buses.index[n.buses.carrier == "H2"])
h2["country"] = country[h2.index]
h2["elec"] = elec_bus[h2.index]

# electricity demand per node (AC and low-voltage buses; in the sector network part of the
# electricity demand sits on the low-voltage buses)
load = n.loads_t.p_set.mean().reindex(n.loads.index).fillna(n.loads.p_set)
is_elec = n.loads.bus.map(n.buses.carrier).isin(["AC", "low voltage"])
src = load[is_elec] if load[is_elec].sum() > 0 else load
h2["elec_load_MW"] = h2.elec.map(src.groupby(n.loads.bus[src.index].map(elec_bus)).sum()).fillna(0.0)
total = h2.groupby("country").elec_load_MW.transform("sum")
count = h2.groupby("country").elec_load_MW.transform("size")
h2["share"] = (h2.elec_load_MW / total).where(total > 0, 1 / count)     # equal split as fallback
missing = [c for c in demand.index if c not in set(h2.country)]
if missing:
    raise ValueError(f"No hydrogen node found for: {missing}")

# remove what an earlier run of this script added
for comp, carriers in [("Load", [CARRIER]), ("Generator", [IMPORT_CARRIER, BACKSTOP_CARRIER])]:
    df = n.df(comp)
    old = df.index[df.carrier.isin(carriers)]
    if len(old):
        remove(comp, old)
        print(f"Removed {len(old)} {comp.lower()}s from an earlier run")
for c in [CARRIER, IMPORT_CARRIER, BACKSTOP_CARRIER]:
    if c not in n.carriers.index:
        n.add("Carrier", c, co2_emissions=0.0)

# ---------------------------------------------------------------- 1) demand
d = h2[h2.country.isin(demand.index)].copy()
d["demand_GWh"] = d.share * d.country.map(demand)
d = d[d.demand_GWh > 0]
if abs(d.demand_GWh.sum() - demand.sum()) > 0.01 * demand.sum():
    raise ValueError(f"Hydrogen demand added ({d.demand_GWh.sum():.0f} GWh) differs from TYNDP ({demand.sum():.0f} GWh)")
add_many("Load", d.index + f" {CARRIER}", bus=d.index, carrier=CARRIER,
         p_set=(d.demand_GWh * 1e3 / 8760).values)                     # GWh/a -> MW, constant

# ---------------------------------------------------------------- 2) import at the main node
main = h2[h2.country.isin(IMPORT_COUNTRIES)].sort_values("share").groupby("country").tail(1)
add_many("Generator", main.index + f" {IMPORT_CARRIER}", bus=main.index, carrier=IMPORT_CARRIER,
         p_nom_extendable=True, capital_cost=0.0, marginal_cost=IMPORT_PRICE)

# ---------------------------------------------------------------- 3) backstop at every node
add_many("Generator", h2.index + f" {BACKSTOP_CARRIER}", bus=h2.index, carrier=BACKSTOP_CARRIER,
         p_nom_extendable=True, capital_cost=0.0, marginal_cost=BACKSTOP_PRICE)

# ---------------------------------------------------------------- 4) model's own hydrogen demand
# The TYNDP demand is the total hydrogen demand (industry incl. ammonia, transport, ...).
# PyPSA-Earth adds its own hydrogen uses (fuel-cell vehicles, shipping, ammonia via
# Haber-Bosch); they are set to zero so that nothing is counted twice.
own = n.loads.index[n.loads.carrier.isin(MODEL_H2_LOADS)]
own_TWh = (n.get_switchable_as_dense("Load", "p_set")[own].mean() * 8760 / 1e6).groupby(n.loads.carrier[own]).sum()
n.loads.loc[own, "p_set"] = 0.0
cols = n.loads_t.p_set.columns.intersection(own)
if len(cols):
    n.loads_t.p_set[cols] = 0.0
print("Model's own hydrogen-based demand set to zero [TWh/a]: "
      + ", ".join(f"{c} {v:.1f}" for c, v in own_TWh.items()))

# ---------------------------------------------------------------- 5) port export and fossil hydrogen
export_loads = n.loads.index[n.loads.carrier == "H2 export"]
if REMOVE_EXPORT and len(export_loads):
    n.loads.loc[export_loads, "p_set"] = 0.0
    cols = n.loads_t.p_set.columns.intersection(export_loads)
    if len(cols):
        n.loads_t.p_set[cols] = 0.0
    print(f"Port export set to zero: {list(export_loads)}")
fossil = n.links.index[n.links.carrier.isin(FOSSIL_H2)]
if len(fossil):
    n.links.loc[fossil, ["p_nom", "p_nom_max"]] = 0.0
    n.links.loc[fossil, "p_nom_extendable"] = False
    print(f"Blocked {len(fossil)} SMR links (green hydrogen only)")

n.export_to_netcdf(NETWORK)

# ---------------------------------------------------------------- report
print(f"\nHydrogen demand added to {NETWORK}\n")
print(d[["country", "elec", "share", "demand_GWh"]].assign(demand_TWh=d.demand_GWh / 1e3)
      .drop(columns="demand_GWh").round(3).to_string())
print(f"\nTotal demand: {d.demand_GWh.sum() / 1e3:.1f} TWh/a ({d.demand_GWh.sum() / 1e3 / 33.33:.2f} Mt H2)")
print(f"Import ({IMPORT_PRICE:.0f} EUR/MWh) at: {', '.join(main.index)}")
print(f"Backstop ({BACKSTOP_PRICE:.0f} EUR/MWh) at all {len(h2)} hydrogen nodes")
prod = n.links[n.links.bus1.isin(h2.index)].groupby("carrier").p_nom_extendable.agg(["size", "all"])
print("\nLinks that deliver into the hydrogen nodes (count, extendable):")
print(prod.to_string())
