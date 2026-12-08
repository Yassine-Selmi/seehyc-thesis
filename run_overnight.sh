#!/bin/bash
SOPTS=3h bash run_seehyc8.sh 2>&1 | tee logs/run_seehyc8_3h.log
SOPTS=3h IMPORT_PRICE=171 EXPORT_COUNTRIES=BG,RO bash run_seehyc8.sh 2>&1 | tee logs/run_seehyc8_3h_export171.log
