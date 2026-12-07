# Caesar 4.2.0 (bd67ad322, branch feat/passification-4.2) on the TEDD benchmarks

One run each, `caesar verify FILE --timeout 30 [--no-passify]`, in a 4-core,
~11 GB VM, two jobs in parallel. Times are wall clock, so treat them as
indicative only. "refuted" = counter-example (expected for the XFAIL files).

| instance | passify | --no-passify |
|---|---|---|
| `brp_2` | 0.05s | 0.04s |
| `brp_4` | 0.19s | 0.05s |
| `brp_6` | 5.79s | 0.14s |
| `brp_8` | timeout | 0.29s |
| `brp_10` | timeout | 2.40s |
| `brp_12` | timeout | 17.54s |
| `coupon_collector_2_u2` | 0.04s | 0.04s |
| `coupon_collector_3_u2` | 0.04s | 0.04s |
| `coupon_collector_3_u3` | 0.05s | 0.05s |
| `coupon_collector_4_u3` | 0.82s | 0.78s |
| `coupon_collector_4_u4` | 5.69s | 5.69s |
| `geo_grid_2` | timeout | 0.07s |
| `geo_grid_3` | timeout | 0.55s |
| `geo_grid_4` | timeout | 7.68s |
| `geo_grid_5` | timeout | timeout |
| `grid_2` | 0.05s | 0.04s |
| `grid_3` | timeout | 0.03s |
| `grid_4` | timeout | 0.10s |
| `grid_6` | timeout | 0.16s |
| `grid_8` | timeout | 1.77s |
| `grid_cond_wlp_2` | refuted 0.04s | refuted 0.03s |
| `grid_cond_wlp_3` | refuted 0.09s | refuted 0.04s |
| `grid_cond_wlp_4` | 0.34s | 0.05s |
| `grid_cond_wlp_6` | timeout | 0.28s |
| `grid_cond_wlp_8` | timeout | 3.66s |
| `grid_cond_wp_2` | 0.04s | 0.03s |
| `grid_cond_wp_3` | 0.08s | 0.03s |
| `grid_cond_wp_4` | 1.53s | 0.04s |
| `grid_cond_wp_6` | timeout | 0.17s |
| `grid_cond_wp_8` | timeout | 2.18s |
| `lossy_sum_5` | timeout | 0.04s |
| `lossy_sum_8` | timeout | 0.09s |
| `lossy_sum_10` | timeout | 0.57s |
| `lossy_sum_12` | timeout | 2.08s |
| `lshift_5` | 0.03s | 0.03s |
| `lshift_10` | 1.12s | 1.14s |
| `lshift_20` | timeout | timeout |
| `lshift_40` | timeout | timeout |
| `multiply` | 0.04s | 0.04s |
| `nondet_brp_2` | 0.05s | 0.05s |
| `nondet_brp_4` | 0.25s | 0.26s |
| `nondet_brp_6` | 3.52s | 3.38s |
| `nondet_brp_8` | timeout | timeout |
| `nondet_brp_10` | timeout | timeout |
| `nondet_brp_12` | timeout | timeout |
| `nondet_geo_grid_2` | 0.25s | 0.25s |
| `nondet_geo_grid_3` | 6.53s | 6.56s |
| `nondet_geo_grid_4` | timeout | timeout |
| `nondet_geo_grid_5` | timeout | timeout |
| `nondet_grid_2` | 0.03s | 0.03s |
| `nondet_grid_3` | 0.03s | 0.03s |
| `nondet_grid_4` | 0.03s | 0.03s |
| `nondet_grid_6` | 0.10s | 0.10s |
| `nondet_grid_8` | 1.14s | 1.17s |
| `nondet_grow_2` | 0.03s | 0.03s |
| `nondet_grow_4` | 0.04s | 0.04s |
| `nondet_grow_8` | 0.34s | 0.34s |
| `nondet_grow_16` | timeout | timeout |
| `plane_5` | 0.06s | 0.03s |
| `plane_10` | timeout | 0.03s |
| `plane_20` | timeout | 0.04s |
| `plane_50` | timeout | 0.09s |
| `rabin_1` | 1.38s | 0.12s |
| `rabin_2` | timeout | 2.13s |
| `rabin_3` | timeout | timeout |
| `refute_brp_cond_wlp_3` | refuted 0.06s | refuted 0.03s |
| `refute_brp_cond_wlp_5` | refuted 0.21s | refuted 0.04s |
| `refute_brp_cond_wlp_10` | timeout | refuted 1.21s |
| `rshift_2` | 0.03s | 0.03s |
| `rshift_4` | 0.03s | 0.03s |
| `rshift_6` | 0.05s | 0.05s |
| `rshift_8` | 0.16s | 0.16s |
| `rshift_10` | 1.11s | 1.12s |
| `uniform_grid_walk_2` | 0.26s | 0.03s |
| `uniform_grid_walk_3` | timeout | 0.06s |
| `uniform_grid_walk_4` | timeout | 0.42s |
| `uniform_grid_walk_5` | timeout | 9.03s |
| `uniform_grid_walk_6` | timeout | timeout |
| `uniform_grid_walk_cond_wlp_2` | 0.14s | 0.04s |
| `uniform_grid_walk_cond_wlp_3` | 4.29s | 0.33s |
| `uniform_grid_walk_cond_wlp_4` | timeout | 11.80s |
| `uniform_grid_walk_cond_wlp_5` | timeout | timeout |
| `uniform_grid_walk_cond_wp_2` | timeout | 0.04s |
| `uniform_grid_walk_cond_wp_3` | timeout | 0.23s |
| `uniform_grid_walk_cond_wp_4` | timeout | 7.47s |
| `uniform_grid_walk_cond_wp_5` | timeout | timeout |
