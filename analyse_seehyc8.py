"""Evaluate one solved scenario of the 8-country SEEHyC model (seehyc8).

Usage (from the pypsa-earth folder):
    python analyse_seehyc8.py results/seehyc8_6h_seehyc
    python analyse_seehyc8.py results/seehyc8_6h_bg_ro_hu_at_de
The folder is the one written by run_seehyc8.sh; the tables go to <folder>/analysis/.

Tables
  1 corridor_flows.csv        flow and utilisation of every corridor section
  2 h2_pipelines_built.csv    additional H2 pipelines built by the model (per country pair)
  3 h2_balance_TWh.csv        hydrogen balance per country (production, import, demand, trade)
  4 h2_country_summary.csv    electrolysers, full-load hours, hydrogen price per country
  5 h2_nodes_BG_RO.csv        the same per model region in Bulgaria and Romania
  6 capacity_vs_targets.csv   wind and solar capacity against the national 2030 targets
  7 electricity_supply_TWh.csv electricity generation per country and carrier
  8 checks                    hourly renewable matching per country, backstop, CO2 price
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pypsa

FOLDER = Path(sys.argv[1] if len(sys.argv) > 1 else "results/seehyc8_6h_seehyc")
COUNTRIES = ["GR", "BG", "RO", "HU", "SK", "CZ", "AT", "DE"]          # south-east to north-west
MODEL_PIPES = ["H2 pipeline", "H2 pipeline repurposed"]
RES = ["solar", "solar rooftop", "onwind", "offwind-ac", "offwind-dc", "ror", "hydro", "solar H2", "onwind H2"]
MATCHING = ["csp", "solar", "onwind", "offwind-ac", "offwind-dc", "ror", "hydro", "solar H2", "onwind H2"]
KG_PER_MWH = 1000 / 33.33

files = sorted(FOLDER.glob("elec_s_*.nc"))
if not files:
    raise FileNotFoundError(f"No solved network (elec_s_*.nc) in {FOLDER}")
n = pypsa.Network(str(files[0]))
OUT = FOLDER / "analysis"
OUT.mkdir(parents=True, exist_ok=True)
pd.set_option("display.width", 220)
pd.set_option("display.max_columns", 30)
w = n.snapshot_weightings.generators
hours = w.sum()

location = n.buses.get("location", pd.Series("", index=n.buses.index)).fillna("")
country = n.buses.country.where(n.buses.country != "", location.map(n.buses.country))
node = location.where(location != "", n.buses.index.to_series())        # electricity node of every bus
h2_buses = n.buses.index[(n.buses.carrier == "H2") & country.isin(COUNTRIES)]
order = {c: i for i, c in enumerate(COUNTRIES)}


def pair(b0, b1):
    a, b = sorted((country[b0], country[b1]), key=lambda c: order.get(c, 99))
    return f"{a}-{b}"


def save(df, name, title, digits=2):
    df.to_csv(OUT / name)
    print(f"\n{title}")
    print(df.round(digits).to_string() if len(df) else "   none")


print(f"Network: {files[0]}")
print(f"Snapshots: {len(n.snapshots)} x {w.iloc[0]:.0f} h; total system cost {n.objective / 1e9:.2f} bn EUR/a")

# ---------------------------------------------------------------- 1 corridor
cl = n.links[n.links.carrier.str.startswith("H2 corridor")]
p = n.links_t.p0.reindex(columns=cl.index, fill_value=0.0)               # > 0: in route direction
flows = pd.DataFrame({
    "section": [f"{node[a]} -> {node[b]}" for a, b in zip(cl.bus0, cl.bus1)],
    "length_km": cl.length,
    "capacity_GW": cl.p_nom / 1e3,
    "forward_TWh": p.clip(lower=0).mul(w, axis=0).sum() / 1e6,
    "backward_TWh": -p.clip(upper=0).mul(w, axis=0).sum() / 1e6,
})
flows["utilisation_pct"] = 100 * p.abs().mul(w, axis=0).sum() / (cl.p_nom * hours)
flows["hours_full"] = (p.abs().ge(0.99 * cl.p_nom) * w.values[:, None]).sum()
flows = flows.set_index("section")
save(flows, "corridor_flows.csv", f"1) {cl.carrier.iloc[0] if len(cl) else 'no corridor'}: flows per section "
     "(TWh H2/a; forward = towards Germany)")

# ---------------------------------------------------------------- 2 model-built pipelines
mp = n.links[n.links.carrier.isin(MODEL_PIPES) & (n.links.p_nom_opt > 1)].copy()
mp["pair"] = [pair(a, b) for a, b in zip(mp.bus0, mp.bus1)]
mp["flow_TWh"] = n.links_t.p0.reindex(columns=mp.index, fill_value=0).abs().mul(w, axis=0).sum() / 1e6
built = mp.groupby(["pair", "carrier"]).agg(GW=("p_nom_opt", lambda x: x.sum() / 1e3),
                                            km=("length", "sum"), flow_TWh=("flow_TWh", "sum"))
save(built, "h2_pipelines_built.csv", "2) H2 pipelines built by the model in addition to the corridor")


# ---------------------------------------------------------------- 3 hydrogen balance
def energy_balance(buses):
    parts = []
    for c in ["Generator", "Load", "Store", "StorageUnit"]:
        df = n.df(c)
        sel = df.index[df.bus.isin(buses)]
        if sel.empty:
            continue
        power = (n.get_switchable_as_dense("Load", "p_set")[sel] if c == "Load"
                 else n.pnl(c)["p"].reindex(columns=sel, fill_value=0.0))
        parts.append(pd.DataFrame({"bus": df.loc[sel, "bus"], "carrier": df.loc[sel, "carrier"],
                                   "MWh": power.mul(w, axis=0).sum() * df.loc[sel, "sign"]}))
    for port in [c[3:] for c in n.links.columns if c.startswith("bus") and c[3:].isdigit()]:
        if n.links_t.get(f"p{port}") is None or n.links_t[f"p{port}"].empty:
            continue
        sel = n.links.index[n.links[f"bus{port}"].isin(buses)]
        if sel.empty:
            continue
        e = -n.links_t[f"p{port}"].reindex(columns=sel, fill_value=0.0).mul(w, axis=0).sum()
        carrier = n.links.loc[sel, "carrier"].where(~n.links.loc[sel, "carrier"].str.startswith("H2 corridor"),
                                                    "H2 corridor")
        carrier = carrier.where(~carrier.isin(MODEL_PIPES), "H2 pipelines (model)")
        parts.append(pd.DataFrame({"bus": n.links.loc[sel, f"bus{port}"], "carrier": carrier, "MWh": e}))
    return pd.concat(parts)


bal = energy_balance(h2_buses)
bal["country"] = bal.bus.map(country)
balance = bal.pivot_table(index="carrier", columns="country", values="MWh", aggfunc="sum", fill_value=0) / 1e6
balance = balance.reindex(columns=[c for c in COUNTRIES if c in balance.columns])
balance = balance[balance.abs().max(axis=1) > 0.005]
balance["Total"] = balance.sum(axis=1)
save(balance, "h2_balance_TWh.csv", "3) Hydrogen balance per country (TWh H2/a; + supply/inflow, - use/outflow; "
     "pipelines and corridor include transit within the country)")

# ---------------------------------------------------------------- 4/5 electrolysers and price
ely = n.links[n.links.carrier == "H2 Electrolysis"]
el_in = n.links_t.p0.reindex(columns=ely.index, fill_value=0.0)
h2_load = n.loads[n.loads.bus.isin(h2_buses) & (n.loads.carrier == "H2 demand TYNDP")]
load_w = n.get_switchable_as_dense("Load", "p_set")[h2_load.index].mul(w, axis=0).sum().groupby(h2_load.bus).sum()
price = n.buses_t.marginal_price.reindex(columns=h2_buses).mul(w, axis=0).sum() / hours


def summary_by(key_bus, key_ely, index):
    s = pd.DataFrame(index=index)
    s["electrolyser_GW_el"] = ely.p_nom_opt.groupby(key_ely).sum() / 1e3
    s["electricity_in_TWh"] = el_in.mul(w, axis=0).sum().groupby(key_ely).sum() / 1e6
    s["H2_out_TWh"] = (el_in.mul(w, axis=0).sum() * ely.efficiency).groupby(key_ely).sum() / 1e6
    s["full_load_hours"] = (s.electricity_in_TWh * 1e3 / s.electrolyser_GW_el).where(s.electrolyser_GW_el > 0.01)
    s["H2_demand_TWh"] = load_w.groupby(key_bus[load_w.index]).sum() / 1e6
    lw = load_w.reindex(h2_buses).fillna(0) + 1e-9                     # demand-weighted price
    s["H2_price_EUR_per_MWh"] = (price * lw).groupby(key_bus[h2_buses]).sum() / lw.groupby(key_bus[h2_buses]).sum()
    s["H2_price_EUR_per_kg"] = s.H2_price_EUR_per_MWh / KG_PER_MWH
    return s.fillna({"electrolyser_GW_el": 0, "electricity_in_TWh": 0, "H2_out_TWh": 0, "H2_demand_TWh": 0})


summary = summary_by(country, ely.bus0.map(country), [c for c in COUNTRIES if c in set(country[h2_buses])])
save(summary, "h2_country_summary.csv", "4) Electrolysers and average hydrogen price per country")
focus = h2_buses[country[h2_buses].isin(["BG", "RO"])]
nodes = summary_by(node, ely.bus0.map(node), sorted(node[focus]))
save(nodes, "h2_nodes_BG_RO.csv", "5) The same per model region in Bulgaria and Romania")

# ---------------------------------------------------------------- 6 capacity vs targets
g = n.generators[n.generators.carrier.isin(RES)].copy()
g["country"] = g.bus.map(country)
cf = n.generators_t.p_max_pu.reindex(columns=g.index).mean().fillna(g.p_max_pu)
g["cf_x_GW"] = cf * g.p_nom_opt
cap = g.groupby(["country", "carrier"]).agg(today_GW=("p_nom_min", "sum"), built_GW=("p_nom_opt", "sum"),
                                           cf_x_GW=("cf_x_GW", "sum"))
cap["mean_cf"] = cap.cf_x_GW / cap.built_GW.where(cap.built_GW > 0)
cap[["today_GW", "built_GW"]] /= 1e3
cap = cap.drop(columns="cf_x_GW")
lim_file = FOLDER / "agg_p_nom_minmax_2030.csv"
if lim_file.exists():
    lim = pd.read_csv(lim_file, index_col=[0, 1], header=[0, 1])["2030"]["max"] / 1e3
    cap["limit_GW"] = lim.reindex(cap.index)
    cap["at_limit"] = cap.built_GW >= 0.999 * cap.limit_GW
cap = cap[cap.built_GW > 0.01]
save(cap, "capacity_vs_targets.csv", "6) Wind and solar: today, built by the model, 2030 limit, capacity factor")

# ---------------------------------------------------------------- 7 electricity supply
ac = n.buses.index[(n.buses.carrier == "AC") & country.isin(COUNTRIES)]
el = energy_balance(ac)
el["country"] = el.bus.map(country)
supply = el[el.MWh > 0].pivot_table(index="carrier", columns="country", values="MWh", aggfunc="sum",
                                    fill_value=0) / 1e6
supply = supply.reindex(columns=[c for c in COUNTRIES if c in supply.columns], fill_value=0)
supply = supply[supply.max(axis=1) > 0.05]
supply["Total"] = supply.sum(axis=1)
save(supply.sort_values("Total", ascending=False), "electricity_supply_TWh.csv",
     "7) Electricity supply per country (TWh/a; generation and inflows on links, AC lines not included)", 1)

# ---------------------------------------------------------------- 8 checks
print("\n8) Checks")
gm = n.generators[n.generators.carrier.isin(MATCHING)]
res_p = n.generators_t.p.reindex(columns=gm.index, fill_value=0).T.groupby(gm.bus.map(country)).sum().T
su = n.storage_units[n.storage_units.carrier.isin(MATCHING)]
if len(su):
    disp = n.storage_units_t.p.reindex(columns=su.index, fill_value=0).clip(lower=0)
    res_p = res_p.add(disp.T.groupby(su.bus.map(country)).sum().T, fill_value=0)
ely_p = el_in.T.groupby(ely.bus0.map(country)).sum().T
gap = (ely_p - res_p.reindex(columns=ely_p.columns, fill_value=0)).max()
print("   hourly matching (max. electrolysis minus renewable generation per country, MW; <= 0 is fine):")
print("   " + ", ".join(f"{c} {v:.0f}" for c, v in gap.items()))
for carrier in ["H2 import (other routes)", "H2 unserved"]:
    gi = n.generators.index[n.generators.carrier == carrier]
    e = n.generators_t.p.reindex(columns=gi, fill_value=0).mul(w, axis=0).sum()
    per = e.groupby(n.generators.loc[gi, "bus"].map(country)).sum() / 1e6
    print(f"   {carrier}: {e.sum() / 1e6:.2f} TWh/a  " + ", ".join(f"{c} {v:.2f}" for c, v in per.items() if v > 0.005))
if "CO2Limit" in n.global_constraints.index:
    co2 = n.global_constraints.loc["CO2Limit"]
    print(f"   CO2 cap {co2.constant / 1e6:.0f} Mt, CO2 price {abs(co2.mu):.1f} EUR/t")
print(f"\nAll tables saved to {OUT}/")
