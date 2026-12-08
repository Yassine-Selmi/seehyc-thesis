"""Add a planned hydrogen corridor to the PyPSA-Earth network (one corridor per scenario).

The corridor is described by its route (waypoints with coordinates, see data/seehyc/route_*.csv):
every waypoint is assigned to the nearest hydrogen node of its country, and one fixed,
bidirectional H2 link is added between consecutive nodes. This works for any number of
model regions per country (e.g. Bulgaria 3, Romania 4).

  Scenario 1  seehyc          SEEHyC: GR - BG - RO - HU - SK - CZ - DE (project description)
  Scenario 2  bg_ro_hu_at_de  own corridor: BG - RO - HU - AT - DE along BRUA, HU-RO H2 corridor,
                              WAG / Penta West to Bavaria

Modelling choices (thesis, section 3.3):
  - capacity: 80 GWh/d (3.33 GW) for both corridors, so that they can be compared directly
  - length: route length along the waypoints (published section lengths where available)
  - cost: the model's own annualised cost for new and repurposed H2 pipelines [EUR/(MW km a)],
    weighted by the new-build share of each section
  - fixed planned capacity, flow in both directions; earlier corridor links are removed first

Run from the pypsa-earth folder:  python add_corridor.py seehyc      (or: bg_ro_hu_at_de)
Resolution: SOPTS=3h python add_corridor.py seehyc   (default 6h)
"""
import os
import shutil
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pypsa

SOPTS = os.environ.get("SOPTS", "6h")
NETWORK = f"results/seehyc8/prenetworks/elec_s_25_ec_lcopt_Co2L0.45-CCL-3h_{SOPTS}_2030_0.07_export.nc"
CORRIDORS = {
    "seehyc": ("data/seehyc/route_seehyc.csv", "H2 corridor SEEHyC"),
    "bg_ro_hu_at_de": ("data/seehyc/route_bg_ro_hu_at_de.csv", "H2 corridor BG-RO-HU-AT-DE"),
}
CAPACITY_GWH_D = 80              # initial design throughput of SEEHyC, used for both corridors
GCV_TO_LHV = 1.176               # ENTSOG TYNDP 2024 H2 IGI report, p. 18 (NCV -> GCV factor)
COMMISSIONING = 2032
MIN_LOAD_SHARE = 0.02            # ignore tiny one-bus regions (e.g. islands) when assigning waypoints
OUT_DIR = Path("results/seehyc8")

name = sys.argv[1] if len(sys.argv) > 1 else "seehyc"
route_file, carrier = CORRIDORS[name]
route = pd.read_csv(route_file)

n = pypsa.Network(NETWORK)
backup = Path(NETWORK).with_name(Path(NETWORK).stem + "_before_corridor.nc")
if not backup.exists():
    shutil.copy(NETWORK, backup)
    print(f"Backup of the original network: {backup}")

# ---------------------------------------------------------------- hydrogen nodes per country
location = n.buses.get("location", pd.Series("", index=n.buses.index)).fillna("")
country = n.buses.country.where(n.buses.country != "", location.map(n.buses.country))
elec_bus = location.where(location != "", n.buses.index.to_series())
h2 = n.buses[(n.buses.carrier == "H2")].copy()
h2["country"] = country[h2.index]
h2["elec"] = elec_bus[h2.index]
load = n.loads_t.p_set.mean().reindex(n.loads.index).fillna(n.loads.p_set)
load_by_elec = load.groupby(n.loads.bus.map(elec_bus)).sum()
h2["load"] = h2.elec.map(load_by_elec).fillna(0)
h2["share"] = h2.load / h2.groupby("country").load.transform("sum")
candidates = h2[h2.share >= MIN_LOAD_SHARE]


def haversine(lat0, lon0, lat1, lon1):
    lat0, lon0, lat1, lon1 = map(np.radians, (lat0, lon0, lat1, lon1))
    h = np.sin((lat1 - lat0) / 2) ** 2 + np.cos(lat0) * np.cos(lat1) * np.sin((lon1 - lon0) / 2) ** 2
    return 2 * 6371 * np.arcsin(np.sqrt(h))


def nearest(row):
    c = candidates[candidates.country == row.country]
    if c.empty:
        raise ValueError(f"No hydrogen node in {row.country} for waypoint {row.point}")
    d = haversine(row.lat, row.lon, n.buses.loc[c.elec, "y"].values, n.buses.loc[c.elec, "x"].values)
    return c.index[int(np.argmin(d))]


route["bus"] = route.apply(nearest, axis=1)

# ---------------------------------------------------------------- model cost per MW and km
pipes = n.links[n.links.carrier.isin(["H2 pipeline", "H2 pipeline repurposed"]) & (n.links.length > 0)]
cost_new = (pipes[pipes.carrier == "H2 pipeline"].eval("capital_cost / length")).median()
cost_rep = (pipes[pipes.carrier == "H2 pipeline repurposed"].eval("capital_cost / length")).median()
lifetime = pipes[pipes.carrier == "H2 pipeline"].lifetime.median()

# ---------------------------------------------------------------- links between consecutive nodes
links, start, length, new_km = [], route.bus.iloc[0], 0.0, 0.0
for i in range(len(route) - 1):
    seg = route.iloc[i]
    length += seg.length_km
    new_km += seg.length_km * seg.new_share
    nxt = route.bus.iloc[i + 1]
    if nxt != start:
        links.append(dict(bus0=start, bus1=nxt, length_km=length, new_km=new_km))
        start, length, new_km = nxt, 0.0, 0.0
if length > 0:                                   # route sections inside the last node
    links[-1]["length_km"] += length
    links[-1]["new_km"] += new_km

links = pd.DataFrame(links)
links["route"] = [f"{h2.country[a]}-{h2.country[b]}" for a, b in zip(links.bus0, links.bus1)]
links["from_node"] = links.bus0.map(h2.elec)
links["to_node"] = links.bus1.map(h2.elec)
links["new_share"] = links.new_km / links.length_km
links["cost_EUR_per_MW_km_a"] = links.new_share * cost_new + (1 - links.new_share) * cost_rep
links["capital_cost"] = links.cost_EUR_per_MW_km_a * links.length_km
links["p_nom_MW"] = CAPACITY_GWH_D * 1000 / 24 / GCV_TO_LHV     # 80 GWh/d (GCV) = 2.83 GW (LHV)
links.index = [f"{carrier} {a} - {b}" for a, b in zip(links.from_node, links.to_node)]

# remove every corridor from an earlier run (only one corridor per scenario)
old = n.links.index[n.links.carrier.str.startswith("H2 corridor")]
if len(old):
    (n.mremove if hasattr(n, "mremove") else n.remove)("Link", old)
    print(f"Removed {len(old)} corridor links from an earlier run")
if carrier not in n.carriers.index:
    n.add("Carrier", carrier)

add_many = n.madd if hasattr(n, "madd") else n.add
add_many("Link", links.index, bus0=links.bus0.values, bus1=links.bus1.values, carrier=carrier,
         p_nom=links.p_nom_MW.values, p_nom_extendable=False, p_min_pu=-1,
         length=links.length_km.values, capital_cost=links.capital_cost.values,
         lifetime=lifetime, build_year=COMMISSIONING)
n.export_to_netcdf(NETWORK)

# ---------------------------------------------------------------- report
links["annual_cost_MEUR"] = links.capital_cost * links.p_nom_MW / 1e6
OUT_DIR.mkdir(parents=True, exist_ok=True)
table = links[["route", "from_node", "to_node", "length_km", "new_share", "cost_EUR_per_MW_km_a",
               "p_nom_MW", "annual_cost_MEUR"]]
table.to_csv(OUT_DIR / f"corridor_{name}.csv")
pd.set_option("display.width", 200)
print(f"\n{carrier}: {len(links)} links added to {NETWORK}")
print(f"Model costs: new {cost_new:.1f}, repurposed {cost_rep:.1f} EUR/(MW km a)\n")
print("Waypoints -> model nodes:")
print(route[["point", "country", "bus"]].to_string(index=False))
print()
print(table.round(2).to_string(index=False))
print(f"\nRoute length {links.length_km.sum():.0f} km, capacity {CAPACITY_GWH_D} GWh/d "
      f"({links.p_nom_MW.iloc[0]:.0f} MW), annualised cost {links.annual_cost_MEUR.sum():.0f} MEUR/a")
