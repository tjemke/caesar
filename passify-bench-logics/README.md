# Z3 arithmetic fragment of each passify-bench query (2026-12-09)

Queries built with caesar at `107c242b9` (branch `feat/passification-4.2-vibed-modes`; the dumps' header says
`81bbd6e7e, dirty`, i.e. the uncommitted changes that became `107c242b9`), bundled Z3 4.15.1 (static, same as the bench build), via
`caesar verify FILE [--no-passify] --no-slice-error --z3-probe --no-verify --smt-dir ...` (`probe_all.py`,
`--mem 2500 --timeout 300`). No final SAT check was run.

Passify settings: no `--passify-*` option was given, so the passify column uses that build's defaults:
`--passify-preset legacy` (the behaviour before these options existed), i.e. `--passify-dists keep
--passify-calls abort --passify-lists abort --passify-opposite-choice abort --passify-opposite-assume keep`, and
`--passify-report silent`. The no-passify column adds only `--no-passify`. Other flags: `--no-slice-error`
(matches the bench's `--no-slice-error` modes), `--z3-probe`, `--no-verify`, `--smt-dir`; no `--z3-seed` (Z3's
default seed). The local-program tables used the same flags.

**Caveat: the runtimes come from a different build.** `runs-20261208-152829` was run on 2026-12-08 with
`passify_bench_parallel.sh`'s default binary `target-linux/release/caesar` (not in this checkout). The CSV records
no caesar version. `src/` is identical in `bd67ad322` (the build `passify-bench-findings.md` cites for query
shapes) and `81bbd6e7e`, but whether the bench binary was built from a clean tree is unknown. Either way it
predates the `--passify-*` options of `107c242b9`. Joining its runtimes with these fragments assumes that
`--passify-preset legacy` reproduces the old passify exactly, as its help text claims. That is not verified. A
check that needs no solving: run the bench's binary with `--z3-probe --no-verify --smt-dir` on a few files and
compare the queries with the dumps from this build.

- `z3-probes.csv`: caesar's `--z3-probe` output per proc (`summarize.py`). Probes reject anything with
  datatypes/arrays/UF, so lists and `diverging` show `none` there.
- `z3-autoconfig-features.csv`: Z3's static features (HAS_INT/HAS_REAL/NUM_NON_LINEAR/NUM_QUANTIFIERS, theory
  families) as collected by the SMT kernel's auto-config in incremental mode (`features.py` + `z3run.c`, each dump
  run with `:timeout 1` and a `(push)` before `(check-sat)`).
- `runtimes-by-logic.csv` / `runtimes-by-logic-slice-error.csv`: the above joined with
  `runs-20261208-152829/passify-bench.csv` (`join_runtimes.py`), 25 seeds per mode. Timeouts count as 60 s, so
  medians and ratios involving them are lower bounds. `extrapolated = yes`: the query was too large to build here
  (2.5 GB/300 s) and the class is taken from the family's smaller instances, which all agree.

## Fragment per family

| family | `--no-passify` | passify |
|---|---|---|
| `irwin_hall`, `tortoise_hare` (except `tortoise_hare2`) | LRA | NIRA |
| `monte_carlo_pi` | NRA | NIRA |
| `plane` | decided by unfolder | NIRA |
| `diverging2` | quantified NRA + UF + datatype | quantified NIRA |
| `multiply`, `nondet_grow` | NIRA | NIRA |
| `brp`, `refute_brp_cond_wlp`, `geo_grid`, `rabin` | LIRA | LIRA |
| `grid`, `grid_cond_*`, `uniform_grid_walk*` | decided by unfolder | LIRA |
| `lossy_sum` | LIRA + arrays + datatype | same; 9–19× more expressions, 1 → 734…180 222 constants |
| `lshift`, `rshift`, `nondet_brp`, `nondet_geo_grid` | as above, LIRA (+lists) | identical query (passify no-op) |
| `coupon_collector`, `nondet_grid`, `tortoise_hare2` | decided by unfolder | decided by unfolder |
| `flanagan-saxe/abs` | parse error | parse error |

## Runtime vs. fragment (`--no-slice-error`)

| transition | files | solved np | solved p | gmean wall ratio p/np |
|---|---|---|---|---|
| passify no-op (control) | 28 | 500/700 | 500/700 | 0.99 |
| decided → decided | 6 | 150/150 | 150/150 | 1.00 |
| NIRA → NIRA (`multiply`) | 1 | 25/25 | 25/25 | 1.02 |
| LRA → NIRA | 10 | 175/250 | 152/250 | ≥ 3.3 |
| NRA → NIRA | 5 | 100/125 | 25/125 | ≥ 17 |
| decided → NIRA (`plane`) | 4 | 100/100 | 27/100 | ≥ 246 |
| LIRA → LIRA | 16 | 350/400 | 174/400 | ≥ 17 |
| LIRA+lists → LIRA+lists (`lossy_sum`) | 4 | 100/100 | 0/100 | ≥ 292 |
| decided → LIRA | 25 | 625/625 | 275/625 | ≥ 41 |

The slice-error runs give the same picture.

- The largest ratios are in the linear (LIRA) groups, where passify makes the query 100–100 000× larger in
  constants. In the NIRA groups the query grows only 2–8×.
- Per constant, NIRA is much worse. Passified NIRA queries stop solving at about 60–300 constants
  (`irwin_hall16`: 60, `monte_carlo_pi4`: 93, `plane_10`: 314). Passified LIRA queries mostly still solve with
  thousands to tens of thousands of constants (`refute_brp_cond_wlp_10`: 59 407, `uniform_grid_walk_cond_wlp_3`:
  31 875, `grid_cond_wlp_6`: 26 396). Exceptions exist (`grid_3`: 336, `lossy_sum_5`: 542).
- Among the escalations, NRA → NIRA (`monte_carlo_pi`, already nonlinear; passify adds Ints) breaks down earliest.
  It is solved in 0.08 s without passify and times out at size 4. LRA → NIRA degrades gradually:
  `irwin_hall` SAT-check ratio 3×, 7×, 55×, 82× for sizes 2, 4, 8, 10, then 2/25 solved at 16.
- Caveat: each fragment transition is essentially one or two program families. All escalations are
  continuous-artifacts programs and all LIRA ones are tedds programs, so the fragment cannot be separated from
  program structure with this data.
- `lossy_sum` is not a passify no-op, unlike the other list programs (`lshift`, `rshift`). It goes from 100/100
  to 0/100 solved. Both modes grow as 2^bnd (5 independent coin flips, no paths merge). Without passify, `x`,
  `j` and `c` are substituted, leaving only `init_A` with literal indices `select(A, 0..bnd-1)`. With passify,
  the unfolder un-shares the VC and gives every `havoc` fresh constants per path (`src/opt/unfolder.rs:243`).
  For bnd = 5 that is 286 `x`, 255 `j` and 192 `c` constants (32 copies per assignment once all 5 flips have
  branched), each `x` and `j` with a `>= 0` assert. Expressions grow 14× (bnd 5) to 19× (bnd 12); the file
  grows 9× to 12×.

  | bnd | no-passify: decls / asserts / bytes | passify: decls / asserts / bytes |
  |---|---|---|
  | 5 | 1 / 2 / 9.7 KB | 734 / 543 / 84 KB |
  | 8 | 1 / 2 / 90 KB | 8 190 / 5 887 / 978 KB |
  | 10 | 1 / 2 / 427 KB | 38 910 / 27 647 / 4.8 MB |
  | 12 | 1 / 2 / 2.0 MB | 180 222 / 126 975 / 23 MB |

  Decls include `init_A`; asserts are one `>= 0` per UInt constant plus the VC. Copies per passified variable
  for bnd = 5: `x_k` 1, 1, 2, 2, 4, 4, 8, 8, 16, 16, then 32 for every later k; `j_k` 1, 2, 4, 8, 16, then 32;
  `c_k` 32 throughout. They double with each coin flip until all 2^5 paths have branched.
- Why `lossy_sum` stops solving although the query is only ~10× larger (hypothesis, not tested): without
  passify the array reads are `select(init_A, 0)` … `select(init_A, bnd-1)` with literal indices, so Z3 sees
  bnd fixed Int terms. With passify they become `select(init_A, j_k)` with a fresh symbolic index per path
  (32 paths × 5 reads for bnd = 5), and whether two reads denote the same element depends on chains of
  `j_k = j_{k-1} + 1`. Support: passified `brp_4` (653 constants, no arrays) solves in 0.38 s, while passified
  `lossy_sum_5` (542 non-Boolean constants) times out on 25/25 seeds. Test: a variant with `A` as bnd separate
  `UInt` inputs `a_0 … a_{bnd-1}` instead of `[]UInt`, reading `A[j]` through `if j == i` branches. Passify
  still makes `j` symbolic, but no arrays are involved. If that variant solves under passify, the arrays are
  the cause.

## Programs outside passify-bench (`local-programs-*.csv`)

Same classification for `pgcl/examples-heyvl` and `tests/{case-studies,domains,loop-rules,loopfree-prob}`, with
plain `caesar verify` (RUN lines ignored). Many of these queries count as "NIRA" only because an Iverson bracket
multiplies an expectation (`(* (+ 1.0 x) (ite c 1.0 0.0))`, e.g. `pgcl/brp1`). Z3's NUM_NON_LINEAR counts that
as nonlinear, but it is not a product of two unknown numbers.
