#!/usr/bin/env bash
set -u
S=/tmp/claude-1000/-work/563900d9-17c6-42a8-a4b1-03812d513bd4/scratchpad
T=passify-bench/tedds; C=passify-bench/continuous-artifacts
$S/e2e.sh $S/e2e-A2 "1 2 3 4 5 6 7 8 9 10" $T/brp_4.heyvl $T/brp_6.heyvl $T/grid_cond_wlp_3.heyvl $T/grid_cond_wlp_4.heyvl $T/grid_cond_wp_4.heyvl $C/irwin_hall10.heyvl $C/irwin_hall16.heyvl $T/plane_5.heyvl $T/rabin_1.heyvl $T/refute_brp_cond_wlp_5.heyvl $T/refute_brp_cond_wlp_10.heyvl $C/tortoise_hare8.heyvl $T/uniform_grid_walk_2.heyvl $T/uniform_grid_walk_cond_wlp_2.heyvl $T/uniform_grid_walk_cond_wlp_3.heyvl
$S/e2e.sh $S/e2e-C2 "1 2 3" $T/coupon_collector_4_u4.heyvl $T/nondet_brp_6.heyvl $T/lshift_10.heyvl $T/nondet_geo_grid_3.heyvl $T/rshift_8.heyvl $T/multiply.heyvl
$S/e2e.sh $S/e2e-B2 "1 2" $T/brp_8.heyvl $T/geo_grid_2.heyvl $T/grid_3.heyvl $T/grid_cond_wlp_6.heyvl $T/grid_cond_wp_6.heyvl $T/lossy_sum_5.heyvl $C/monte_carlo_pi4.heyvl $T/plane_10.heyvl $T/plane_20.heyvl $T/uniform_grid_walk_3.heyvl $T/uniform_grid_walk_cond_wp_2.heyvl $T/rabin_2.heyvl
