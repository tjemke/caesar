# passify-bench: findings (2026-12-09)

Data: `runs-20261208-152829/passify-bench.csv` (104 files × 4 modes × Z3 seeds 1–25). Query shapes from
`--no-slice-error --no-verify --smt-dir`, build `bd67ad322` with Z3 5.4.1 from nixpkgs (the bench host's Z3 may differ).

- **Without passify the unfolder decides 40 files outright**: the query is `(assert (not true))` (or `(not false)`
  for XFAIL). `grid_*`, `grid_cond_wp_*`, `grid_cond_wlp_*`, `plane_*`, `uniform_grid_walk_{2..5}`,
  `uniform_grid_walk_cond_{wp,wlp}_{2..4}`, `nondet_grid_*`, `coupon_collector_*`, `tortoise_hare2`.
  Nearly decided (few free constants, SAT check < 10 % of the time per proc): `geo_grid_{3,4}`, `rabin_{1,2}`,
  `nondet_geo_grid_{2,3}`, `nondet_brp_{6,8}`, `lshift_*`, `rshift_{6,8,10}`.
- **Passify is a no-op** (whole task falls back) on `lshift_*`, `rshift_*`, `coupon_collector_*` (list variables) and
  `nondet_*` (direction mismatch): same query in both modes.
- **With passify the unfolder still prunes but cannot fold values**: every path keeps its guards and fresh
  constants. Queries grow 10–1000× (`grid_6`: `(not true)` → 4.3 MB / 36 824 constants; `brp_10`: 6 → 73 768
  constants); `grid_8`, `grid_cond_*_8`, `geo_grid_4`, `uniform_grid_walk_5`, `uniform_grid_walk_cond_*_4`, `brp_12`
  do not even finish building the query in 2.5 GB.
- **Instability caused by passify**:
  - nonlinear arithmetic: `var N: UInt = 4` is passified, so `j / N` becomes division by a variable
    (`irwin_hall`, `tortoise_hare`, `monte_carlo_pi`). The passified `irwin_hall16` query times out on 6/6 seeds in
    Z3's incremental mode (what caesar uses), and solves in 4–7 s with `N` replaced by its value. `plane_*`: the flip
    probability `1/(10-i)` depends on a passified `i`.
  - size alone (linear): `brp_6` (24/25, 7–60 s), `grid_cond_wlp_6`, `grid_cond_wp_4`,
    `uniform_grid_walk_cond_wlp_3`.
- **Not caused by passify**: `diverging2` (3/25 already without passify), seed variance of `nondet_brp_8`/`brp_12`
  (only in slice-error modes; passify is a no-op on `nondet_brp`), `geo_grid_5`, `uniform_grid_walk_6`,
  `uniform_grid_walk_cond_*_5` (resource limits without passify), `flanagan-saxe/abs` (fails in both modes).
