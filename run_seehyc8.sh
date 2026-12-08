#!/bin/bash
# Both scenarios of the 8-country SEEHyC model (2030):
#   S1 seehyc          SEEHyC corridor GR-BG-RO-HU-SK-CZ-DE
#   S2 bg_ro_hu_at_de  own corridor BG-RO-HU-AT-DE
# Test (6h):   bash run_seehyc8.sh 2>&1 | tee logs/run_seehyc8_6h.log
# Final (3h):  SOPTS=3h bash run_seehyc8.sh 2>&1 | tee logs/run_seehyc8_3h.log
# Only one scenario:  bash run_seehyc8.sh seehyc
# Export build-out (dedicated wind/solar for H2 in BG and RO):
#              EXPORT_COUNTRIES=BG,RO bash run_seehyc8.sh 2>&1 | tee logs/run_seehyc8_6h_export.log
set -eo pipefail
export SOPTS=${SOPTS:-6h}
CFG=config.seehyc8.yaml
NAME=elec_s_25_ec_lcopt_Co2L0.45-CCL-3h_${SOPTS}_2030_0.07
PRE=results/seehyc8/prenetworks/${NAME}_export.nc
POST=results/seehyc8/postnetworks/${NAME}.nc
SCENARIOS=${@:-seehyc bg_ro_hu_at_de}
SMK="snakemake -c all --configfile $CFG --rerun-triggers=mtime --rerun-incomplete"

echo "=== $(date '+%F %T')  1) build the network ($SOPTS)"
$SMK "$PRE"

echo "=== $(date '+%F %T')  2) hydrogen demand, import, existing renewables, capacity limits"
python add_h2_demand.py
python keep_existing_renewables.py
python limit_biomass.py
python build_ccl_limits.py
python add_export_res.py          # export build-out only if EXPORT_COUNTRIES is set

for SC in $SCENARIOS; do
    OUT=results/seehyc8_${SOPTS}_${SC}${EXPORT_COUNTRIES:+_export}${IMPORT_PRICE:+_import${IMPORT_PRICE}}
    echo "=== $(date '+%F %T')  3) $SC: add the corridor"
    python add_corridor.py "$SC"

    echo "=== $(date '+%F %T')  4) $SC: solve (only the solve step may run)"
    $SMK "$POST" --allowed-rules solve_sector_network copy_config

    echo "=== $(date '+%F %T')  5) $SC: save to $OUT"
    mkdir -p "$OUT"
    cp "$POST" "$OUT"/
    cp results/seehyc8/corridor_${SC}.csv data/seehyc/agg_p_nom_minmax_2030.csv "$OUT"/
    cp logs/seehyc8/solve_network/${NAME}_solver.log "$OUT"/ 2>/dev/null || true
    grep -E "Optimal objective|Barrier solved|Model status|Status" "$OUT"/${NAME}_solver.log 2>/dev/null | tail -n 3 || true
done

echo "=== $(date '+%F %T')  all done"
