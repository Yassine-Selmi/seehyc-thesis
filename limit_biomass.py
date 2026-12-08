"""Limit the solid biomass supply per country to today's use (Eurostat 2023).

PyPSA-Earth turns the conventional carrier "biomass" into a fuel generator on the
solid biomass buses that is extendable without limit (about 7.4 EUR/MWh, CO2-free).
With a CO2 price of more than 150 EUR/t the model then burns far more biomass than
exists (e.g. about 500 TWh/a of fuel in Austria). This script sets an annual limit
per country: the gross inland consumption of primary solid biofuels in 2023,
Eurostat nrg_bal_c (siec R5110-5150_W6000RI). Biomass use can therefore be shifted
between sectors and nodes, but not grow beyond today's level.

Implementation: PyPSA 0.30 has no annual energy limit per generator, so the biomass
generators of each country get their own carrier ("biomass AT", ...) and one PyPSA
global constraint of type "operational_limit" per country limits their total
annual output.

Input: data/seehyc/eurostat_solid_biofuels.json (download command in the thesis log)
Run from the pypsa-earth folder AFTER keep_existing_renewables.py:  python limit_biomass.py
"""
import json
import os

import numpy as np
import pandas as pd
import pypsa

SOPTS = os.environ.get("SOPTS", "6h")
NETWORK = f"results/seehyc8/prenetworks/elec_s_25_ec_lcopt_Co2L0.45-CCL-3h_{SOPTS}_2030_0.07_export.nc"
SOURCE = "data/seehyc/eurostat_solid_biofuels.json"
EUROSTAT_GEO = {"EL": "GR"}
MARGIN = 1.05                 # the limit is at least 5 % above the fixed biomass demand of the model

pd.set_option("display.width", 200)

# ---------------------------------------------------------------- Eurostat (JSON-stat 2.0)
js = json.load(open(SOURCE))
ids, sizes = js["id"], js["size"]
geo_index = js["dimension"]["geo"]["category"]["index"]
unit = list(js["dimension"]["unit"]["category"]["index"])[0]
strides = np.cumprod([1] + sizes[::-1][:-1])[::-1]
pos = ids.index("geo")
values = {}
for g, gi in geo_index.items():
    flat = sum(strides[k] * (gi if k == pos else 0) for k in range(len(ids)))
    v = js["value"].get(str(flat))
    if v is not None:
        values[EUROSTAT_GEO.get(g, g)] = v
to_mwh = {"TJ": 1e3 / 3.6, "GWH": 1e3, "KTOE": 11630.0}[unit]
use_2023 = pd.Series(values) * to_mwh                                 # MWh/a
print(f"Eurostat solid biofuels, unit {unit}, year {list(js['dimension']['time']['category']['index'])}")

# ---------------------------------------------------------------- model
n = pypsa.Network(NETWORK)
w = n.snapshot_weightings.generators
loc = n.buses.get("location", pd.Series("", index=n.buses.index)).fillna("")
country = n.buses.country.where(n.buses.country.fillna("") != "", loc.map(n.buses.country))
country = country.where(country.fillna("") != "", n.buses.index.str[:2])

fuel_buses = n.buses.index[n.buses.carrier.isin(["biomass", "solid biomass"])]
gens = n.generators[n.generators.bus.isin(fuel_buses)
                    & (n.generators.carrier.isin(["biomass", "solid biomass"])
                       | n.generators.carrier.str.match(r"^biomass [A-Z]{2}$"))]
loads = n.loads[n.loads.bus.isin(fuel_buses)]
fixed = (n.get_switchable_as_dense("Load", "p_set")[loads.index].mul(w, axis=0).sum()
         .groupby(loads.bus).sum())                                      # MWh/a fixed demand per bus
fixed_c = fixed.groupby(country[fixed.index]).sum()

old = n.global_constraints.index[n.global_constraints.index.astype(str).str.startswith("biomass limit ")]
if len(old):
    (n.mremove if hasattr(n, "mremove") else n.remove)("GlobalConstraint", old)
base = n.carriers.loc["biomass"] if "biomass" in n.carriers.index else None

rows = []
for c, gi in gens.groupby(gens.bus.map(country)):
    limit = max(use_2023.get(c, np.nan), MARGIN * fixed_c.get(c, 0.0))
    carrier = f"biomass {c}"
    if carrier not in n.carriers.index:
        n.add("Carrier", carrier, co2_emissions=0.0 if base is None else base.co2_emissions,
              nice_name=f"Solid biomass {c}")
    n.generators.loc[gi.index, "carrier"] = carrier
    n.add("GlobalConstraint", f"biomass limit {c}", type="operational_limit",
          carrier_attribute=carrier, sense="<=", constant=limit)
    rows.append(dict(country=c, eurostat_2023_TWh=use_2023.get(c, np.nan) / 1e6,
                     fixed_demand_TWh=fixed_c.get(c, 0.0) / 1e6, limit_TWh=limit / 1e6, generators=len(gi)))

n.export_to_netcdf(NETWORK)
print(f"Annual biomass limits (global constraints 'biomass limit XX') set in {NETWORK}\n")
print(pd.DataFrame(rows).set_index("country").round(1).to_string())
