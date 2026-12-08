# Hydrogen corridors from Southeast Europe to Germany – model extensions of PyPSA-Earth

Code and input data of the bachelor thesis

> M. Y. Selmi, *Hydrogen Corridors from Southeast Europe to Germany: Infrastructure Pathways, Costs and
> Implications for European Energy Import Dependence*, Bachelor thesis, OTH Regensburg, 2026
> (HySEE – Hydrogen in Southeast Europe, work package 2).

The scripts extend the open-source energy system model [PyPSA-Earth](https://github.com/pypsa-meets-earth/pypsa-earth)
(version 0.9.0, sector-coupled) for eight countries (GR, BG, RO, HU, SK, CZ, AT, DE) in the reference year 2030 and
compare two hydrogen corridors to Germany:

* **S1** – South-East European Hydrogen Corridor (SEEHyC): GR – BG – RO – HU – SK – CZ – DE, 2,902 km
* **S2** – own route: BG – RO – HU – AT – DE (BRUA route, WAG / Penta West), 1,531 km

Both corridors have a fixed capacity of 80 GWh/d (gross calorific value) = 2.83 GW (lower heating value).
This repository reproduces the state `thesis-final` of the thesis.

## Contents

| File | Purpose |
|---|---|
| `config.seehyc8.yaml` | PyPSA-Earth configuration (countries, 25 clusters, Co2L0.45-CCL-3h, Gurobi) |
| `patch_spatial_matching.py` | renewable hydrogen rule per country and time step (patch of `scripts/solve_network.py`) |
| `patch_lhv.py` | conversion of the TYNDP demand and the corridor capacity from GCV to LHV (already applied here) |
| `add_h2_demand.py` | TYNDP 2024 hydrogen demand per region, import option at DE and AT, backstop |
| `keep_existing_renewables.py` | existing wind and solar capacity as lower limit, removal of German nuclear capacity |
| `limit_biomass.py` | annual solid biomass limit per country |
| `build_ccl_limits.py` | national 2030 wind and solar targets as capacity limits |
| `add_export_res.py` | export option: off-grid wind and solar plants with electrolysers in BG and RO |
| `add_corridor.py` | corridor links from the waypoint files (length, new-build share, cost) |
| `run_seehyc8.sh`, `run_lhv.sh` | build, modify and solve all scenarios of the thesis |
| `analyse_seehyc8.py`, `compare_scenarios.py`, `lcoh_export_parks.py`, `export_for_figures.py`, `plot_seehyc8_maps.py` | evaluation, tables and maps |
| `data/seehyc/` | input data: corridor routes, hydrogen demand, national targets, biomass limits, EDGAR CO₂ data |

## How to reproduce

1. Install PyPSA-Earth 0.9.0 and its conda environment (`pypsa-earth`) as described in its documentation.
   A Gurobi licence is required for the solver settings used here (academic licences are available).
2. Copy all files of this repository into the root folder of PyPSA-Earth (`data/seehyc/` into `data/seehyc/`).
3. Run once: `python patch_spatial_matching.py`
4. Run all scenarios: `bash run_lhv.sh 2>&1 | tee logs/run_lhv.log`
   (four main scenarios S1/S2 × framework cases A/B and the comparison runs A+E and B−E, 3-hourly resolution).

Results are written to `results/seehyc8_3h_*`. One scenario takes several hours on a desktop computer.

## Data sources

TYNDP 2024 hydrogen demand (ENTSOG), Ember 2030 renewable target tracker, Eurostat energy balances (solid biofuels),
EDGAR 2025 (fossil CO₂ emissions 1990), technology-data v0.13.2, project data of the SEEHyC operators. Full
references are given in the thesis.

## Licence

The scripts modify and extend PyPSA-Earth, which is published under the AGPL-3.0-or-later licence; they are therefore
published under the same licence. The input data remain subject to the licences of their original sources.
