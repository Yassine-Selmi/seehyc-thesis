"""Thesis v7: convert the hydrogen quantities from the TYNDP / operators (GCV) to the model basis (LHV).

ENTSOG, TYNDP 2024 H2 IGI report, p. 18: all energy values are stated as gross calorific value (GCV);
the conversion factor from NCV to GCV is 1.176. The hydrogen flows in PyPSA (electrolysis efficiency,
import price, loads) are on LHV basis, so the demand and the corridor capacity are divided by 1.176.

Run once from the pypsa-earth folder:  python patch_lhv.py   (safe to run again)
"""
from pathlib import Path

LINE = 'GCV_TO_LHV = 1.176               # ENTSOG TYNDP 2024 H2 IGI report, p. 18 (NCV -> GCV factor)\n'


def patch(fname, anchor, insert_after, replace=None):
    p = Path(fname)
    s = p.read_text(encoding="utf-8")
    if "GCV_TO_LHV" in s:
        print(f"{fname}: already patched")
        return
    Path(fname + ".bak_gcv").write_text(s, encoding="utf-8")
    if anchor not in s:
        raise SystemExit(f"{fname}: anchor not found - nothing changed")
    s = s.replace(anchor, anchor + insert_after, 1)
    for old, new in (replace or []):
        if old not in s:
            raise SystemExit(f"{fname}: line not found: {old}")
        s = s.replace(old, new, 1)
    p.write_text(s, encoding="utf-8")
    print(f"{fname}: patched (backup {fname}.bak_gcv)")


patch("add_h2_demand.py",
      'demand = pd.read_csv(DEMAND, comment="#").set_index("country").h2_demand_2030_GWh\n',
      LINE + 'demand = demand / GCV_TO_LHV     # TYNDP values are GCV, the model works with LHV\n')
patch("add_corridor.py",
      'CAPACITY_GWH_D = 80              # initial design throughput of SEEHyC, used for both corridors\n',
      LINE,
      [('links["p_nom_MW"] = CAPACITY_GWH_D * 1000 / 24',
        'links["p_nom_MW"] = CAPACITY_GWH_D * 1000 / 24 / GCV_TO_LHV     # 80 GWh/d (GCV) = 2.83 GW (LHV)')])
