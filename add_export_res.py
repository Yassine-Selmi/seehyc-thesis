"""Scenario "export build-out": dedicated wind and solar parks for hydrogen in BG and RO.

In the scenarios with national 2030 targets, Bulgaria and Romania have no surplus
renewable electricity for hydrogen. Export projects (e.g. the HySEE / SEEHyC project
ideas) usually plan their own wind and solar parks that feed electrolysers directly.
This script adds, for every model region of the export countries:
  - a separate electricity bus "<node> H2 RES" (not connected to the power grid)
  - new onshore wind and solar generators on it ("onwind H2", "solar H2"), with the
    same weather profiles and costs as the grid-connected parks of that region; they are
    NOT part of the national targets (CCL), upper limit = remaining technical potential
  - an electrolyser from that bus to the region's hydrogen bus (same cost and efficiency
    as the model's electrolysers)
The hourly renewable rule still applies (the new carriers are matching carriers, see
config policy_config: hydrogen: temporal_matching_carriers).

EXPORT_COUNTRIES=BG,RO python add_export_res.py   -> adds the parks (removes old ones first)
python add_export_res.py                          -> only removes them (scenarios with targets)
"""
import os

import pandas as pd
import pypsa

SOPTS = os.environ.get("SOPTS", "6h")
NETWORK = f"results/seehyc8/prenetworks/elec_s_25_ec_lcopt_Co2L0.45-CCL-3h_{SOPTS}_2030_0.07_export.nc"
COUNTRIES = [c for c in os.environ.get("EXPORT_COUNTRIES", "").split(",") if c]
TECHS = {"onwind": "onwind H2", "solar": "solar H2"}
SUFFIX = " H2 RES"

pd.set_option("display.width", 200)
n = pypsa.Network(NETWORK)
remove = n.mremove if hasattr(n, "mremove") else n.remove
add_many = n.madd if hasattr(n, "madd") else n.add

# ---------------------------------------------------------------- remove an earlier build-out
old_g = n.generators.index[n.generators.carrier.isin(TECHS.values())]
old_l = n.links.index[n.links.index.str.endswith(SUFFIX + " Electrolysis")]
old_b = n.buses.index[n.buses.index.str.endswith(SUFFIX)]
for comp, idx in [("Generator", old_g), ("Link", old_l), ("Bus", old_b)]:
    if len(idx):
        remove(comp, idx)
if len(old_b):
    print(f"Removed an earlier export build-out ({len(old_b)} buses)")

if COUNTRIES:
    for c in TECHS.values():
        if c not in n.carriers.index:
            n.add("Carrier", c, co2_emissions=0.0)
    ac = n.buses[(n.buses.carrier == "AC") & n.buses.country.isin(COUNTRIES)]
    ely = n.links[n.links.carrier == "H2 Electrolysis"]
    rows = []
    for node, b in ac.iterrows():
        e = ely[ely.bus0 == node]
        if e.empty:
            continue
        e = e.iloc[0]
        bus = node + SUFFIX
        n.add("Bus", bus, carrier="AC", x=b.x, y=b.y, country=b.country)
        if "location" in n.buses.columns:
            n.buses.loc[bus, "location"] = node
        for tech, carrier in TECHS.items():
            g = n.generators[(n.generators.bus == node) & (n.generators.carrier == tech)]
            if g.empty:
                continue
            g0 = g.iloc[0]
            name = f"{node} {carrier}"
            p_max = n.generators_t.p_max_pu[g.index[0]] if g.index[0] in n.generators_t.p_max_pu else g0.p_max_pu
            n.add("Generator", name, bus=bus, carrier=carrier, p_nom_extendable=True,
                  p_nom_max=max(g0.p_nom_max - g0.p_nom_min, 0.0), capital_cost=g0.capital_cost,
                  marginal_cost=g0.marginal_cost, lifetime=g0.lifetime, p_max_pu=p_max)
            rows.append(dict(node=node, carrier=carrier, mean_cf=float(pd.Series(p_max).mean()),
                             potential_GW=max(g0.p_nom_max - g0.p_nom_min, 0.0) / 1e3,
                             capital_cost=g0.capital_cost))
        n.add("Link", bus + " Electrolysis", bus0=bus, bus1=e.bus1, carrier="H2 Electrolysis",
              p_nom_extendable=True, efficiency=e.efficiency, capital_cost=e.capital_cost,
              marginal_cost=e.marginal_cost, lifetime=e.lifetime)
    print(f"Export build-out added in {COUNTRIES}: {len(rows)} generators\n")
    print(pd.DataFrame(rows).round(3).to_string(index=False))

n.export_to_netcdf(NETWORK)
