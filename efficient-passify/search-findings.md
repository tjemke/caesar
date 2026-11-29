# Notable findings from the passify / no-passify search

Measured in the cbox VM (4 vCPUs on a Ryzen 9 7900X, 11 GB RAM) with caesar
built from `main`'s flake, using `branchgen.py`, `branchrun.py` and
`branchsearch.py` from this repo. All times are wall-clock seconds.

## 1. Passify's runtime isn't monotone in program size, and that isn't noise

Same shape, current generator:

    python3 branchgen.py --units U --path-len 6 --branch-ratio 0.5 --depth 3 \
        --vars 10 --dup 0 --touch 4 --const-ratio 0.75 --copy-ratio 0.25 --gen-seed 0

| units | passify | `--no-passify` |
|---|---|---|
| 16 | 1.00s | 0.04s |
| 23 | 1.45s | 0.05s |
| 32 | 0.70s | 0.04s |
| 45 | 1.27s | 0.04s |

- Repeats agree to 0.02s, and six Z3 seeds (1–6) give at most 0.17s spread
  per size, so it's reproducible and not solver luck.
- caesar's tracing (`RUST_LOG=caesar=debug`, `time.busy` of the spans) shows
  where the time goes:

  | units | total | unfolding (SMT reachability queries) | final SAT check | passify pass |
  |---|---|---|---|---|
  | 23 | 1.57s | 0.76s | 0.59s | ~0.005s |
  | 32 | 0.71s | 0.39s | 0.16s | ~0.005s |

  About half of passify's time is spent in the unfolding phase, which sends
  SMT reachability queries to prune branches. Passification itself is
  negligible.
- Caveat: 32 units isn't a strict extension of 23 units. The generator picks
  the branch units as the lowest-priority ones among however many units there
  are, so a few units can switch between branch and straight-line code when
  `--units` changes. Making growing `--units` only append units would let this
  be tested cleanly.

## 2. Without the reachability pruning, everything blows up

With `--strict`, which turns the unfolding reachability queries off, both
modes time out at 50s or exhaust the 8 GB memory limit on all four sizes,
where they normally take 0.05–1.5s:

| units | passify | passify `--strict` | `--no-passify` | `--no-passify --strict` |
|---|---|---|---|---|
| 16 | 1.08s | 50.8s timed out | 0.045s | 50.9s timed out |
| 23 | 1.48s | 41.3s out of memory | 0.053s | 42.1s out of memory |
| 32 | 0.83s | 43.0s out of memory | 0.047s | 41.6s out of memory |
| 45 | 1.46s | 50.9s timed out | 0.050s | 47.3s out of memory |

The pruning is what makes these branchy programs feasible at all, and it's
also where passify's overhead shows up. `--strict` is a useful extra
comparison mode: `branchrun.py --modes "passify,--no-passify,--strict"`
(modes are passed through as caesar flags).

## 3. The kernel's out-of-memory killer silently killed four runs

In a `-j 3` crossover search (11 GB VM, caesar's default 8 GB limit per run),
four `--no-passify` runs ended without any message; the kernel's `oom_kill`
counter showed exactly 4 kills. The scripts counted them as unfinished, but
logged their time as the timeout value (10.0s), which they never reached.
The kernel can also kill a *different* worker's run that was fine, showing up
as a spurious failure.

→ Use `--mem` with `jobs × mem` below the machine's RAM.

## 4. caesar reports a timeout in two different ways

It says `Timed out after N seconds` in 22 of the observed cases and
`error: Interrupted` in 5. The scripts originally only recognised the first,
which invalidated an early "best balanced" result (15.1s vs 2.7s). Both are
handled now (`finished()` in `branchrun.py`), but it's an inconsistency in
caesar's output worth fixing.

## 5. Smaller observations

- **Z3 seeds barely matter** for these generated programs: at most about
  10–15% spread. That differs from experience with the test suite, so seed
  sensitivity seems to come from features the generator doesn't produce yet.
- **Passify uses more memory** than `--no-passify` when both succeed: about
  100 MiB vs 67 MiB peak RSS on the saved pair
  (`nopassify_cliff_fast.heyvl` / `nopassify_cliff_oom.heyvl`).
- **Parallel runs slow each other down**: caesar uses one core per run, but
  2/3/4 concurrent runs were 16%/34%/40% slower each in this VM.

## Related: the no-passify cliff pair

`nopassify_cliff_oom.heyvl` and `nopassify_cliff_fast.heyvl` differ in 2 of
886 assignments, generated with

    python3 branchgen.py --units 45 --path-len 6 --branch-ratio 0.6221 (oom) / 0.623 (fast) \
        --depth 3 --vars 6 --dup 2 --const-ratio 0.3732 / 0.3738 \
        --copy-ratio 0.2488 / 0.2492 --gen-seed 0

| program | passify | `--no-passify` |
|---|---|---|
| fast | 0.65s, 98.5 MiB | 0.08s, 66.9 MiB |
| oom | 0.62s, 105.3 MiB | 9.02s, exhausted 8 GB (8204 MiB) |

Passify degrades smoothly; no-passify is either fast or blows up.

## Possible follow-ups

- Make growing `--units` only append units, so size ladders compare like
  with like.
- Record peak memory and exit status per run in the search CSV, so
  out-of-memory kills, caesar's memory limit and timeouts can be told apart
  without rerunning.
