"""Result maps of the four seehyc8 scenarios (2030, 8 countries, 25 regions), drawn from the solved PyPSA networks.

Same style as the earlier maps (plot_results_map.py):
  - colour of each model region = average hydrogen price [EUR/kg]
  - pie per country = hydrogen supply: electrolysis and import via other routes (area = TWh)
  - lines between countries = net annual hydrogen flow over ALL pipelines on that border [TWh/a];
    orange = border crossed by the planned corridor of the scenario, grey = other borders

Why net flows over all pipelines: the corridor and the pipelines built by the model often connect the
same regions. Both are lossless and have no flow cost, so the split of the flow between them is not
unique (the solver may even send hydrogen in opposite directions on the two). Only the total net flow
per border is a robust result.

Run from the pypsa-earth folder:  python plot_seehyc8_maps.py          (3h results)
                                   SOPTS=6h python plot_seehyc8_maps.py (6h test results)
Output: results/seehyc8/maps/ (one map per scenario and a 2x2 comparison)
"""
import os
from pathlib import Path

import geopandas as gpd
import matplotlib.patheffects as pe
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import pypsa
from matplotlib.colors import LinearSegmentedColormap, Normalize
from matplotlib.lines import Line2D
from matplotlib.patches import FancyArrowPatch, Patch, Wedge

SOPTS = os.environ.get("SOPTS", "3h")
SCENARIOS = {   # folder -> (corridor, framework case)
    f"results/seehyc8_{SOPTS}_seehyc": ("S1 SEEHyC", "national targets, import 137 EUR/MWh"),
    f"results/seehyc8_{SOPTS}_bg_ro_hu_at_de": ("S2 BG–RO–HU–AT–DE", "national targets, import 137 EUR/MWh"),
    f"results/seehyc8_{SOPTS}_seehyc_export_import171": ("S1 SEEHyC", "export parks BG/RO, import 171 EUR/MWh"),
    f"results/seehyc8_{SOPTS}_bg_ro_hu_at_de_export_import171": ("S2 BG–RO–HU–AT–DE", "export parks BG/RO, import 171 EUR/MWh"),
}
REGIONS = "resources/seehyc8/bus_regions/regions_onshore_elec_s_25.geojson"
OUT = Path("results/seehyc8/maps")

COUNTRIES = ["GR", "BG", "RO", "HU", "SK", "CZ", "AT", "DE"]      # south-east -> north-west
H2_CARRIERS = ["H2 pipeline", "H2 pipeline repurposed"]           # + every carrier "H2 corridor ..."
SUPPLY = {"H2 Electrolysis": ("Electrolysis", "#1baf7a"),
          "H2 import (other routes)": ("Import via other routes", "#9f9d96")}
CORRIDOR_COLOR, PIPE_COLOR = "#eb6834", "#52514e"
INK, INK_2 = "#0b0b0b", "#52514e"
PRICE_CMAP = LinearSegmentedColormap.from_list("price", ["#cde2fb", "#86b6ef", "#3987e5", "#256abf", "#104281"])
PRICE_RANGE = (4.0, 6.0)           # EUR/kg, same scale in every panel
KG_PER_MWH = 1000 / 33.33
LW_MAX, TWH_MAX = 9.0, 60.0        # line width [pt] at TWH_MAX
R_MAX_KM, PROD_MAX = 170, 200.0    # pie radius [km] at PROD_MAX TWh
HALO = [pe.withStroke(linewidth=2.5, foreground="white")]
ESRI = "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/{}/MapServer/tile/{{z}}/{{y}}/{{x}}"
CREDIT = "Basemap © Esri, HERE, Garmin, © OpenStreetMap contributors"
LABEL_DIR = {"DE": (-1, 0.4), "CZ": (0.2, 1), "SK": (0.5, 1), "AT": (-0.3, -1), "HU": (-0.8, -0.6),
             "RO": (1, 0.3), "BG": (1, -0.4), "GR": (-0.5, -1)}

OUT.mkdir(parents=True, exist_ok=True)
reg_file = Path(REGIONS) if Path(REGIONS).exists() else next(Path("resources/seehyc8").rglob("regions_onshore*25*.geojson"))
regions = gpd.read_file(reg_file).set_index("name").to_crs(3857)


def load(folder):
    """Annual results of one scenario."""
    n = pypsa.Network(str(sorted(Path(folder).glob("elec_s_*.nc"))[0]))
    w = n.snapshot_weightings.generators
    loc = n.buses.get("location", pd.Series("", index=n.buses.index)).fillna("")
    country = n.buses.country.where(n.buses.country.fillna("") != "", loc.map(n.buses.country))
    ac = set(n.buses.index[n.buses.carrier == "AC"])
    prefix = n.buses.index.to_series().str.split(" ").str[:2].str.join(" ")
    node_of = loc.where(loc != "", n.buses.index.to_series())
    node_of = node_of.where(node_of.isin(ac) | ~prefix.isin(ac), prefix)        # e.g. "RO0 1 H2 RES" -> "RO0 1"
    h2 = n.buses.index[(n.buses.carrier == "H2") & country.isin(COUNTRIES)]

    # position of each country = its region with the largest electricity demand
    load_mw = n.loads_t.p_set.mean().reindex(n.loads.index).fillna(n.loads.p_set)
    elec = n.loads.bus.map(n.buses.carrier).isin(["AC", "low voltage"])
    by_node = load_mw[elec].groupby(n.loads.bus[elec].map(node_of)).sum()
    xy = gpd.GeoSeries(gpd.points_from_xy(n.buses.x, n.buses.y), index=n.buses.index, crs=4326).to_crs(3857)
    main = {}
    for c in COUNTRIES:
        nodes = [b for b in ac if country.get(b) == c]
        main[c] = max(nodes, key=lambda b: by_node.get(b, 0.0))
    pos = pd.DataFrame({"x": [xy.x[main[c]] for c in COUNTRIES], "y": [xy.y[main[c]] for c in COUNTRIES]},
                       index=COUNTRIES)

    price = n.buses_t.marginal_price[h2].mul(w, axis=0).sum() / w.sum() / KG_PER_MWH
    price.index = node_of[h2].values

    supply = {}
    lk = n.links[(n.links.carrier == "H2 Electrolysis") & n.links.bus1.isin(h2)]
    e = -n.links_t.p1.reindex(columns=lk.index, fill_value=0).mul(w, axis=0).sum() / 1e6
    supply["H2 Electrolysis"] = e.groupby(lk.bus1.map(country)).sum()
    g = n.generators[(n.generators.carrier == "H2 import (other routes)") & n.generators.bus.isin(h2)]
    e = n.generators_t.p.reindex(columns=g.index, fill_value=0).mul(w, axis=0).sum() / 1e6
    supply["H2 import (other routes)"] = e.groupby(g.bus.map(country)).sum()
    supply = pd.DataFrame(supply).reindex(COUNTRIES).fillna(0).clip(lower=0)

    pipes = n.links[n.links.carrier.isin(H2_CARRIERS) | n.links.carrier.str.startswith("H2 corridor")]
    energy = n.links_t.p0.reindex(columns=pipes.index, fill_value=0).mul(w, axis=0).sum() / 1e6
    flows, corridor_borders = {}, set()
    for name, a, b, carrier in zip(pipes.index, pipes.bus0.map(country), pipes.bus1.map(country), pipes.carrier):
        if a not in COUNTRIES or b not in COUNTRIES or a == b:
            continue
        s, t, sign = (a, b, 1) if COUNTRIES.index(a) < COUNTRIES.index(b) else (b, a, -1)
        flows[(s, t)] = flows.get((s, t), 0.0) + sign * energy[name]
        if carrier.startswith("H2 corridor"):
            corridor_borders.add((s, t))
    flows = pd.Series(flows, dtype=float)

    corr = sorted(Path(folder).glob("corridor_*.csv"))
    corridor_cost = pd.read_csv(corr[0]).annual_cost_MEUR.sum() / 1e3 if corr else 0.0
    return dict(pos=pos, price=price, supply=supply, flows=flows, corridor=corridor_borders,
                cost=n.objective / 1e9 + corridor_cost)


def draw(ax, res, title):
    regions.assign(price=res["price"].reindex(regions.index)).plot(
        ax=ax, column="price", cmap=PRICE_CMAP, norm=Normalize(*PRICE_RANGE),
        alpha=0.9, edgecolor="white", linewidth=0.35, zorder=2, missing_kwds={"color": "#e6e5e1"})
    xmin, ymin, xmax, ymax = regions.total_bounds
    pad = 0.06 * max(xmax - xmin, ymax - ymin)
    ax.set_xlim(xmin - pad, xmax + pad)
    ax.set_ylim(ymin - pad, ymax + pad)
    ax.set_aspect("equal")
    ax.set_axis_off()
    try:
        import contextily as ctx
        ctx.add_basemap(ax, source=ESRI.format("World_Light_Gray_Base"), zorder=1, attribution=False)
        ax.text(0.99, 0.005, CREDIT, transform=ax.transAxes, ha="right", va="bottom",
                fontsize=5.5, color=INK_2, zorder=9)
    except Exception as err:                             # no internet: map without basemap
        print(f"Basemap skipped: {err}")
    ax.set_xlim(xmin - pad, xmax + pad)
    ax.set_ylim(ymin - pad, ymax + pad)
    ax.figure.canvas.draw()
    m_per_pt = (ax.get_xlim()[1] - ax.get_xlim()[0]) / (ax.get_window_extent().width * 72 / ax.figure.dpi)
    pos = res["pos"]

    placed = [tuple(pos.loc[c, ["x", "y"]]) for c in pos.index]      # keep labels off the nodes
    min_dist = 13 * m_per_pt
    for (a, b), twh in sorted(res["flows"].items(), key=lambda kv: -abs(kv[1])):
        if abs(twh) < 0.5:
            continue
        color, z = (CORRIDOR_COLOR, 5) if (a, b) in res["corridor"] else (PIPE_COLOR, 4)
        (x0, y0), (x1, y1) = pos.loc[a, ["x", "y"]], pos.loc[b, ["x", "y"]]
        if twh < 0:                                       # arrow points in flow direction
            x0, y0, x1, y1 = x1, y1, x0, y0
        dx, dy = x1 - x0, y1 - y0
        length = np.hypot(dx, dy)
        ux, uy = dx / length, dy / length
        lw = max(1.2, LW_MAX * abs(twh) / TWH_MAX)
        ax.plot([x0, x1], [y0, y1], color=color, lw=lw, solid_capstyle="butt", zorder=z)
        mx, my = (x0 + x1) / 2, (y0 + y1) / 2
        half = (lw + 5) * m_per_pt
        ax.add_patch(FancyArrowPatch((mx - ux * half, my - uy * half), (mx + ux * half, my + uy * half),
                                     arrowstyle=f"-|>,head_length={0.5 + lw / 10},head_width={0.4 + lw / 12}",
                                     mutation_scale=10, lw=0, color=color, zorder=z + 0.5))
        lab = (lw / 2 + 9) * m_per_pt
        best = None
        for t in (0.5, 0.38, 0.62, 0.28, 0.72):          # try positions along and on both sides of the line
            for side in (1, -1):
                cx = x0 + dx * t - uy * lab * side
                cy = y0 + dy * t + ux * lab * side
                d = min(np.hypot(cx - px, cy - py) for px, py in placed)
                if best is None or d > best[0]:
                    best = (d, cx, cy)
                if d >= min_dist:
                    break
            else:
                continue
            break
        cx, cy = (cx, cy) if d >= min_dist else best[1:]
        placed.append((cx, cy))
        ax.text(cx, cy, f"{abs(twh):.0f}", ha="center", va="center",
                fontsize=7, color=INK, zorder=8, path_effects=HALO)

    r_max = R_MAX_KM * 1e3
    for c, row in res["supply"].iterrows():
        x, y = pos.loc[c, ["x", "y"]]
        total = row.sum()
        r = r_max * np.sqrt(total / PROD_MAX) if total >= 0.5 else 0.0
        if total >= 0.5:
            start = 90.0
            for carrier, value in row.items():
                if value < 0.01 * total:                   # skip slices below 1 % (no hairline seams)
                    continue
                shown = row[row >= 0.01 * total].sum()
                end = start + 360.0 * value / shown
                ax.add_patch(Wedge((x, y), r, start, end, facecolor=SUPPLY[carrier][1],
                                   edgecolor="white", linewidth=1.0, zorder=6))
                start = end
            label = f"{c}\n{total:.0f} TWh"
        else:
            ax.scatter([x], [y], s=18, color=INK_2, edgecolor="white", linewidth=0.8, zorder=6)
            label = c
        d = np.array(LABEL_DIR.get(c, (0, -1)), dtype=float)
        d /= np.hypot(*d)
        dist = r + 6 * m_per_pt
        ha = "left" if d[0] > 0.35 else "right" if d[0] < -0.35 else "center"
        va = "bottom" if d[1] > 0.35 else "top" if d[1] < -0.35 else "center"
        ax.text(x + d[0] * dist, y + d[1] * dist, label, ha=ha, va=va, fontsize=7.5,
                fontweight="bold", color=INK, zorder=8, path_effects=HALO, linespacing=1.1)

    rx, ry = xmin + 0.02 * (xmax - xmin), ymin + 0.10 * (ymax - ymin)
    r_ref = r_max * np.sqrt(100 / PROD_MAX)
    ax.add_patch(plt.Circle((rx + r_ref, ry), r_ref, facecolor="none", edgecolor=INK_2, lw=0.8, zorder=6))
    ax.text(rx + r_ref, ry - r_ref - 6 * m_per_pt, "100 TWh/a", ha="center", va="top", fontsize=6.5,
            color=INK_2, zorder=8, path_effects=HALO)
    ax.set_title(f"{title[0]} – {title[1]}\nTotal system cost incl. corridor {res['cost']:.2f} bn EUR/a",
                 fontsize=9.5, color=INK, loc="left")


def legend_items(results):
    used = [t for t in SUPPLY if any(r["supply"][t].sum() > 0.5 for r in results)]
    items = [Line2D([], [], color=CORRIDOR_COLOR, lw=4, label="Border on the planned corridor, net H$_2$ flow [TWh/a]"),
             Line2D([], [], color=PIPE_COLOR, lw=4, label="Other border, net H$_2$ flow [TWh/a]")]
    items += [Patch(facecolor=SUPPLY[t][1], edgecolor="white", label=f"H$_2$ supply: {SUPPLY[t][0]}") for t in used]
    return items


def finish(fig, axes, results):
    fig.legend(handles=legend_items(results), loc="lower center", ncol=2, fontsize=7.5,
               frameon=False, bbox_to_anchor=(0.5, -0.02))
    sm = plt.cm.ScalarMappable(cmap=PRICE_CMAP, norm=Normalize(*PRICE_RANGE))
    cbar = fig.colorbar(sm, ax=axes, fraction=0.03, pad=0.01, shrink=0.8)
    cbar.set_label("Average hydrogen price [EUR/kg]", fontsize=8, color=INK)
    cbar.ax.tick_params(labelsize=7, colors=INK_2)
    cbar.outline.set_visible(False)


results = {f: load(f) for f in SCENARIOS if Path(f).exists()}
for folder, res in results.items():                      # one map per scenario
    fig, ax = plt.subplots(figsize=(8, 8.4), dpi=300)
    draw(ax, res, SCENARIOS[folder])
    finish(fig, [ax], [res])
    out = OUT / f"map_{Path(folder).name}.png"
    fig.savefig(out, bbox_inches="tight")
    plt.close(fig)
    print(f"Saved {out}")

if len(results) == 4:                                     # 2x2 comparison
    fig, axes = plt.subplots(2, 2, figsize=(15, 15.2), dpi=300)
    fig.subplots_adjust(hspace=0.12, wspace=0.05)
    for ax, (folder, res) in zip(axes.flat, results.items()):
        draw(ax, res, SCENARIOS[folder])
    finish(fig, list(axes.flat), list(results.values()))
    out = OUT / f"map_comparison_{SOPTS}.png"
    fig.savefig(out, bbox_inches="tight")
    print(f"Saved {out}")

for folder, res in results.items():                      # numbers for the captions
    print(f"\n{' – '.join(SCENARIOS[folder])}")
    print("  supply [TWh]:", res["supply"].round(1).to_dict(orient="index"))
    print("  net flows south-east -> north-west [TWh]:", res["flows"].round(1).to_dict())
