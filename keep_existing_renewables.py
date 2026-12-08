"""Keep today's wind and solar capacity in the 2030 network (seehyc8).

PyPSA-Earth sets the renewable capacity of each country to the IRENA statistics
for 2023 (p_nom), but only enforces the capacity found in the power plant
database as a lower limit (p_nom_min). The optimiser could therefore "remove"
existing wind farms. This script sets the lower limit to the 2023 capacity.

Rooftop PV is kept at today's capacity (no expansion): the national 2030 PV
targets (CCL limits) are applied to the carrier "solar" only, so rooftop PV must
not grow outside that limit.

Germany's nuclear plants are removed (phase-out completed on 15 April 2023).

Note: the annualised investment cost of the existing capacity stays in the
objective. This raises the total system cost by the same amount in every
scenario, but does not change the comparison between scenarios.

Run from the pypsa-earth folder BEFORE solving:  python keep_existing_renewables.py
Resolution: SOPTS=3h python keep_existing_renewables.py   (default 6h)
"""
import os

import pandas as pd
import pypsa

SOPTS = os.environ.get("SOPTS", "6h")
NETWORK = f"results/seehyc8/prenetworks/elec_s_25_ec_lcopt_Co2L0.45-CCL-3h_{SOPTS}_2030_0.07_export.nc"
CARRIERS = ["onwind", "offwind-ac", "offwind-dc", "solar", "solar rooftop"]
NO_EXPANSION = ["solar rooftop"]

pd.set_option("display.width", 200)
n = pypsa.Network(NETWORK)
location = n.buses.get("location", pd.Series("", index=n.buses.index)).fillna("")
country = n.buses.country.where(n.buses.country != "", location.map(n.buses.country))

g = n.generators.index[n.generators.carrier.isin(CARRIERS) & n.generators.p_nom_extendable]
before = n.generators.loc[g, "p_nom_min"].copy()
n.generators.loc[g, "p_nom_min"] = n.generators.loc[g, ["p_nom_min", "p_nom"]].max(axis=1)
n.generators.loc[g, "p_nom_max"] = n.generators.loc[g, ["p_nom_max", "p_nom_min"]].max(axis=1)
fixed = g[n.generators.loc[g, "carrier"].isin(NO_EXPANSION)]
n.generators.loc[fixed, "p_nom_max"] = n.generators.loc[fixed, "p_nom_min"]

# German nuclear phase-out: the last three plants were shut down on 15 April 2023 (AtG)
for comp in ["Generator", "Link"]:
    df = n.df(comp)
    bus = df.bus if comp == "Generator" else df.bus1
    nuc = df.index[(df.carrier == "nuclear") & (bus.map(country) == "DE")]
    if len(nuc):
        print(f"Germany: {df.loc[nuc, 'p_nom'].sum() / 1e3:.1f} GW nuclear ({comp}) removed (phase-out 2023)")
        df.loc[nuc, ["p_nom", "p_nom_min", "p_nom_max"]] = 0.0
        df.loc[nuc, "p_nom_extendable"] = False

n.export_to_netcdf(NETWORK)

report = pd.DataFrame({
    "carrier": n.generators.loc[g, "carrier"],
    "country": n.generators.loc[g, "bus"].map(country),
    "min_before_GW": before / 1e3,
    "min_now_GW": n.generators.loc[g, "p_nom_min"] / 1e3,
    "max_GW": n.generators.loc[g, "p_nom_max"].clip(upper=1e7) / 1e3,
}).groupby(["carrier", "country"]).sum()
report = report[report.min_now_GW > 0.01]
print(f"Lower limits for existing renewables set in {NETWORK} (rooftop PV fixed)\n")
print(report.round(2).to_string())
print(f"\nTotal: {report.min_before_GW.sum():.1f} GW before, {report.min_now_GW.sum():.1f} GW now")
report.to_csv("results/seehyc8/existing_renewables.csv")
