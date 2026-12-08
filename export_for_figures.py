"""Collect the data for the thesis figures from all solved scenarios into one zip file.

Usage: python export_for_figures.py results/seehyc8_3h_*
Writes results/figure_data_<date>.zip (small CSV files only, no networks).
"""
import sys
import zipfile
from datetime import date
from pathlib import Path

import pandas as pd
import pypsa

folders = [Path(f) for f in sys.argv[1:] if Path(f).is_dir()]
zip_path = Path(f"results/figure_data_{date.today():%Y%m%d}.zip")
with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
    for f in folders:
        nc = sorted(f.glob("elec_s_*.nc"))
        if not nc:
            continue
        n = pypsa.Network(str(nc[0]))
        w = n.snapshot_weightings.generators
        loc = n.buses.get("location", pd.Series("", index=n.buses.index)).fillna("")
        country = n.buses.country.where(n.buses.country.fillna("") != "", loc.map(n.buses.country))
        buses = n.buses[["x", "y", "carrier"]].assign(country=country, location=loc)
        buses = buses[buses.carrier.isin(["AC", "H2"])]
        h2 = n.links[n.links.carrier.str.contains("H2 pipeline|H2 corridor|H2 Electrolysis")]
        p0 = n.links_t.p0.reindex(columns=h2.index, fill_value=0.0)
        links = h2[["bus0", "bus1", "carrier", "length", "p_nom", "p_nom_opt", "capital_cost", "efficiency"]].assign(
            forward_MWh=p0.clip(lower=0).mul(w, axis=0).sum(),
            backward_MWh=-p0.clip(upper=0).mul(w, axis=0).sum())
        gen = n.generators.assign(country=n.generators.bus.map(country),
                                  energy_MWh=n.generators_t.p.reindex(columns=n.generators.index, fill_value=0)
                                  .mul(w, axis=0).sum())
        gens = gen[["bus", "carrier", "country", "p_nom_min", "p_nom_opt", "p_nom_max", "capital_cost", "energy_MWh"]]
        prices = n.buses_t.marginal_price.reindex(columns=buses.index).mul(w, axis=0).sum() / w.sum()
        meta = pd.Series({"objective_EUR": getattr(n, "objective", float("nan")), "snapshots": len(n.snapshots),
                          "hours_per_snapshot": float(w.iloc[0]),
                          "co2_price": abs(n.global_constraints.mu.get("CO2Limit", float("nan")))})
        for name, df in [("buses", buses.assign(mean_price=prices)), ("h2_links", links), ("generators", gens),
                         ("meta", meta.to_frame("value"))]:
            z.writestr(f"{f.name}/{name}.csv", df.to_csv())
        for csv in (f / "analysis").glob("*.csv"):
            z.write(csv, f"{f.name}/analysis/{csv.name}")
        for csv in f.glob("*.csv"):
            z.write(csv, f"{f.name}/{csv.name}")
        print(f"added {f.name}")
    for extra in ["data/seehyc/route_seehyc.csv", "data/seehyc/route_bg_ro_hu_at_de.csv",
                  "data/seehyc/res_targets_2030.csv", "data/seehyc/h2_demand_2030.csv"]:
        if Path(extra).exists():
            z.write(extra, f"inputs/{Path(extra).name}")
print(f"\nSaved {zip_path} ({zip_path.stat().st_size / 1e6:.1f} MB) - please attach this file in the chat")
