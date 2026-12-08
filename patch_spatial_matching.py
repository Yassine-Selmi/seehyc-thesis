"""Patch scripts/solve_network.py: renewable hydrogen rule per country.

PyPSA-Earth 0.9.0 has the option policy_config: hydrogen: spatial_matching, but
does not use it: the temporal matching compares the renewable generation of the
WHOLE model with the electrolysis of the whole model. In a model with eight
countries, electrolysers in Germany could then count Greek solar power as green.

This patch replaces hydrogen_temporal_constraint() with a version that, when
spatial_matching is true, adds one constraint per country and period:

    sum renewable generation (country, period) >= allowed_excess x electrolysis input (country, period)

This follows the geographical correlation of the RFNBO rules (same bidding zone;
one bidding zone per country in this model). Without spatial_matching the
behaviour is the same as before.

Run once from the pypsa-earth folder:  python patch_spatial_matching.py
A backup is written to scripts/solve_network.py.bak_seehyc.
"""
import shutil
from pathlib import Path

FILE = Path("scripts/solve_network.py")
START = "def hydrogen_temporal_constraint("
END = "def add_chp_constraints("

NEW = '''def hydrogen_temporal_constraint(
    n: pypsa.Network,
    n_ref: pypsa.Network | None,
    time_period: str,
) -> None:
    """
    Renewable hydrogen rule: electrolysis must be covered by renewable generation
    in every period ("hour", "month" or "year").

    SEEHyC patch (bachelor thesis HySEE WP2): with
    policy_config: hydrogen: spatial_matching: true the rule holds per country
    (geographical correlation of the RFNBO rules); otherwise for the whole model.
    """
    policy = snakemake.params.policy_config["hydrogen"]
    carriers = policy["temporal_matching_carriers"]
    allowed_excess = policy["allowed_excess"]
    techs = policy["matching_technologies"]
    spatial = policy.get("spatial_matching", False)

    # country of every bus (buses without own country refer to their location)
    country = n.buses.country.copy()
    if "location" in n.buses.columns:
        country = country.where(country != "", n.buses.location.map(n.buses.country))

    gens = n.generators.index[n.generators.carrier.isin(carriers)]
    stors = n.storage_units.index[n.storage_units.carrier.isin(carriers)]
    elys = n.links.index[n.links.carrier.isin(techs)]
    w = n.snapshot_weightings["generators"]

    if time_period in ("hour", "hourly"):
        labels = n.snapshots
    elif time_period in ("month", "monthly"):
        labels = n.snapshots.month
    elif time_period in ("year", "yearly"):
        labels = n.snapshots.year
    else:
        raise ValueError(f"Unsupported time period: {time_period}")
    period_da = xr.DataArray(labels, dims=["snapshot"], coords={"snapshot": n.snapshots}, name="period")

    def weighted_sum(var, index, dim):
        weights = pd.DataFrame(np.outer(w, [1.0] * len(index)), index=n.snapshots, columns=index)
        return (weights * var.loc[:, index]).sum(dim=dim)

    if spatial:
        groups = sorted(set(n.links.loc[elys, "bus0"].map(country).dropna()))
    else:
        groups = [None]

    for g in groups:
        if g is None:
            gi, si, ei, name = gens, stors, elys, "H2_temporal_matching"
        else:
            gi = gens[n.generators.loc[gens, "bus"].map(country) == g]
            si = stors[n.storage_units.loc[stors, "bus"].map(country) == g]
            ei = elys[n.links.loc[elys, "bus0"].map(country) == g]
            name = f"H2_temporal_matching_{g}"
        if ei.empty:
            continue
        if gi.empty and si.empty:
            logger.warning(f"No renewable generation for hydrogen matching in {g}: electrolysis set to zero")
        lhs = -allowed_excess * weighted_sum(n.model["Link-p"], ei, "Link")
        if not gi.empty:
            lhs = lhs + weighted_sum(n.model["Generator-p"], gi, "Generator")
        if not si.empty:
            lhs = lhs + weighted_sum(n.model["StorageUnit-p_dispatch"], si, "StorageUnit")
        n.model.add_constraints(lhs.groupby(period_da).sum("snapshot") >= 0.0, name=name)
        logger.info(f"Added {name} ({time_period}ly, {len(gi) + len(si)} renewable units, {len(ei)} electrolysers)")


'''

text = FILE.read_text()
if "SEEHyC patch" in text:
    print("Already patched - nothing to do.")
else:
    i, j = text.index(START), text.index(END)
    shutil.copy(FILE, FILE.with_name(FILE.name + ".bak_seehyc"))
    FILE.write_text(text[:i] + NEW + text[j:])
    print(f"Patched {FILE} (backup: {FILE.name}.bak_seehyc)")
