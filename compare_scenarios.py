"""Compare the solved scenarios side by side (key figures for the thesis).

Usage (after analyse_seehyc8.py has been run for every folder):
    python compare_scenarios.py results/seehyc8_6h_seehyc results/seehyc8_6h_bg_ro_hu_at_de
Writes results/seehyc8_comparison_<resolution>.csv
"""
import sys
from pathlib import Path

import pandas as pd
import pypsa

folders = [Path(f) for f in sys.argv[1:]] or [Path("results/seehyc8_6h_seehyc"),
                                               Path("results/seehyc8_6h_bg_ro_hu_at_de")]
pd.set_option("display.width", 200)
COUNTRIES = ["GR", "BG", "RO", "HU", "SK", "CZ", "AT", "DE"]
rows = {}
for f in folders:
    a = f / "analysis"
    name = f.name.replace("seehyc8_", "")
    r = {}
    n = pypsa.Network(str(sorted(f.glob("elec_s_*.nc"))[0]))
    r["system cost [bn EUR/a]"] = n.objective / 1e9
    co2 = n.global_constraints.mu.get("CO2Limit")
    r["CO2 price [EUR/t]"] = abs(co2) if co2 is not None else float("nan")
    bal = pd.read_csv(a / "h2_balance_TWh.csv", index_col=0)
    for carrier in ["H2 demand TYNDP", "H2 Electrolysis", "H2 import (other routes)", "H2 unserved"]:
        r[f"{carrier} [TWh]"] = bal.loc[carrier, "Total"] if carrier in bal.index else 0.0
    s = pd.read_csv(a / "h2_country_summary.csv", index_col=0)
    for c in COUNTRIES:
        if c in s.index:
            r[f"electrolysis {c} [TWh H2]"] = s.loc[c, "H2_out_TWh"]
    for c in COUNTRIES:
        if c in s.index:
            r[f"H2 price {c} [EUR/kg]"] = s.loc[c, "H2_price_EUR_per_kg"]
    fl = pd.read_csv(a / "corridor_flows.csv", index_col=0)
    r["corridor towards DE [TWh]"] = fl.forward_TWh.sum()
    r["corridor away from DE [TWh]"] = fl.backward_TWh.sum()
    r["corridor mean utilisation [%]"] = fl.utilisation_pct.mean()
    r["corridor flow into DE section [TWh net]"] = fl.forward_TWh.iloc[-1] - fl.backward_TWh.iloc[-1]
    el = pd.read_csv(a / "electricity_supply_TWh.csv", index_col=0)
    for carrier in ["biomass EOP", "CCGT", "OCGT", "coal", "lignite", "nuclear"]:
        if carrier in el.index:
            r[f"electricity {carrier} [TWh]"] = el.loc[carrier, "Total"]
    rows[name] = r

table = pd.DataFrame(rows)
if table.shape[1] == 2:
    table["difference"] = table.iloc[:, 1] - table.iloc[:, 0]
print(table.round(2).to_string())
res = folders[0].name.split("_")[1] if "_" in folders[0].name else "x"
out = Path(f"results/seehyc8_comparison_{res}.csv")
table.to_csv(out)
print(f"\nSaved to {out}")
