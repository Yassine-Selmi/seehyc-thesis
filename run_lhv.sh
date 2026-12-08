#!/bin/bash
# Thesis v7: all 3h scenarios again after the GCV -> LHV correction, plus two comparison runs.
#   A        national targets, import 137 EUR/MWh            S1 + S2
#   B        export parks BG/RO, import 171 EUR/MWh           S1 + S2
#   A+parks  export parks BG/RO, import 137 EUR/MWh           S1 only
#   B-parks  no export parks,    import 171 EUR/MWh           S1 only
# Start:  bash run_lhv.sh 2>&1 | tee logs/run_lhv.log
python -c "import pypsa" || { echo "pypsa not found - first: conda activate pypsa-earth"; exit 1; }
grep -q GCV_TO_LHV add_h2_demand.py && grep -q GCV_TO_LHV add_corridor.py || { echo "first: python patch_lhv.py"; exit 1; }
mkdir -p logs results/old_gcv
for d in results/seehyc8_3h_*; do [ -d "$d" ] && mv "$d" results/old_gcv/; done
echo "### $(date '+%F %T') start"
SOPTS=3h bash run_seehyc8.sh                                      2>&1 | tee logs/lhv_A.log
SOPTS=3h IMPORT_PRICE=171 EXPORT_COUNTRIES=BG,RO bash run_seehyc8.sh 2>&1 | tee logs/lhv_B.log
SOPTS=3h EXPORT_COUNTRIES=BG,RO bash run_seehyc8.sh seehyc        2>&1 | tee logs/lhv_A_parks.log
SOPTS=3h IMPORT_PRICE=171 bash run_seehyc8.sh seehyc              2>&1 | tee logs/lhv_B_noparks.log
echo "### $(date '+%F %T') evaluation"
for d in results/seehyc8_3h_*; do python analyse_seehyc8.py "$d" > "$d/analysis_output.txt" 2>&1; done
python lcoh_export_parks.py results/seehyc8_3h_seehyc_export_import171 > logs/lhv_lcoh.log 2>&1
python compare_scenarios.py results/seehyc8_3h_seehyc results/seehyc8_3h_bg_ro_hu_at_de \
    results/seehyc8_3h_seehyc_export_import171 results/seehyc8_3h_bg_ro_hu_at_de_export_import171 \
    results/seehyc8_3h_seehyc_export results/seehyc8_3h_seehyc_import171
python export_for_figures.py results/seehyc8_3h_*
SOPTS=3h python plot_seehyc8_maps.py
echo "### $(date '+%F %T') copy to Windows"
W=/mnt/c/Users/yasso/Documents/Bachelorarbeit_Ergebnisse/lhv_v7; mkdir -p "$W"
for d in results/seehyc8_3h_*; do
    t="$W/$(basename "$d")"; mkdir -p "$t"
    cp -r "$d"/analysis "$d"/*.csv "$d"/analysis_output.txt "$d"/*.nc "$d"/*solver.log "$t"/ 2>/dev/null
done
cp results/seehyc8_comparison_3h.csv results/figure_data_*.zip logs/lhv_*.log "$W"/ 2>/dev/null
cp -r results/seehyc8/maps "$W"/ 2>/dev/null
echo "### $(date '+%F %T') ALL DONE"; ls "$W"
