# Literature: benchmarks for the arithmetic-fragment gaps (2026-12-09)

Context: `README.md` in this directory classifies every passify-bench query by Z3 arithmetic fragment and joins that
with the runtimes from `runs-20261208-152829`. Everything below comes from one web search session. Unless marked
otherwise, nothing has been downloaded, translated to HeyVL or classified yet. Identifiers (arXiv ids, DOIs) are
given so Zotero can import by identifier. Author lists for Polar, EXIST and the SAS'14 paper were written from
memory and not checked against the papers; importing by identifier corrects them.

Markers: **[useful]**: likely to give benchmarks for a gap soon. **[maybe]**: worth a look, contents not checked.
**[unlikely]**: background only, not immediately useful.

## Gaps these should fill

- **G1** Fragment and program family are confounded: every query that becomes nonlinear is from
  continuous-artifacts, every LIRA one from tedds.
- **G2** No case where passify adds Ints but stays linear (LRA → LIRA), to separate "Ints" from "nonlinear".
- **G3** No nonlinear query where passify really grows the query (only `multiply`, tiny): does passify hurt
  already-nonlinear queries?
- **G4** Quantifiers/UF and arrays each appear in only one family (`diverging2`, `lossy_sum`).
- **G5** No Int-only (LIA/NIA) or Real-only nonlinear queries.
- **Scaling**: most candidates are single proofs; size-parametric families are needed to see growth.

## Already in this repo (classified, see `local-programs-*.csv`)

| gap | programs | fragment (no-passify → passify) |
|---|---|---|
| G2 | `tests/loop-rules` generated `geometric_past`, `main_past` tasks | LRA → LIRA |
| G1 | `tests/case-studies/tortoise-hare.heyvl` | LRA → NIRA |
| G3 | `retry-moments` | NRA → NRA |
| G3 (check first) | `pgcl/examples-heyvl/{brp1,brp2,nested-rabin}`, `kind_brp1`, `slow-dice-roller` | NIRA → NIRA |
| G4 | `zeroconf`, `coupon-collector*`, `fast-dice-roller`, `pgf`, `power-of-two-sampling`, `morris-counting` | quantified NIRA (+ datatypes) |
| G4 | `coupon-collector-manual` | quantified NIRA + arrays + datatypes |
| G5 | `pgcl/examples-heyvl/test_ost`; `esc_spline_ast` | LIA → LIA; decided → LIA |
| — | `noisy_or`, `six-sided-die` | decided → LRA |

Caveat: much of the "NIRA" here is Iverson bracket × expectation (`(* (+ 1.0 x) (ite c 1.0 0.0))`), which Z3's
NUM_NON_LINEAR counts as nonlinear. Check each before using it as a genuinely nonlinear control. Size-parametric:
only `pgcl/brp1–3` (bnd 4/10/20).

## Papers and benchmark sources

### Nonlinear probabilistic programs (G1, G3, G5)

- **[useful]** Moosbrugger, Bartocci, Katoen, Kovács. *The Probabilistic Termination Tool Amber.* Formal Methods in
  System Design, 2023. DOI [10.1007/s10703-023-00424-z](https://link.springer.com/10.1007/s10703-023-00424-z),
  arXiv [2107.13072](https://arxiv.org/abs/2107.13072), PMC
  [PMC10689562](https://www.ncbi.nlm.nih.gov/pmc/articles/PMC10689562/). Code and a suite of 50 polynomial
  probabilistic programs: [github.com/probing-lab/amber](https://www.github.com/probing-lab/amber) (`benchmarks/`,
  e.g. `past/2d_bounded_random_walk`); tool page
  [probing-lab.github.io/tools/amber](https://probing-lab.github.io/tools/amber). Polynomial updates make the
  programs nonlinear on their own, which makes them controls for G3. They are termination benchmarks
  (AST/PAST), which Caesar's proof rules in `tests/loop-rules` can encode.
- **[maybe]** Moosbrugger, Bartocci, Katoen, Kovács. *Automated Termination Analysis of Polynomial Probabilistic
  Programs.* ESOP 2021. arXiv [2010.03444](https://arxiv.org/abs/2010.03444), PMC
  [PMC7984538](https://www.ncbi.nlm.nih.gov/pmc/articles/PMC7984538/). Conference predecessor of Amber, probably
  the same programs.
- **[useful]** Moosbrugger, Stankovič, Bartocci, Kovács. *This Is the Moment for Probabilistic Loops* (Polar).
  OOPSLA 2022. arXiv [2204.07185](https://arxiv.org/abs/2204.07185). Code and example loops:
  [github.com/probing-lab/polar](https://github.com/probing-lab/polar) (`documentation/loops`); fork
  [github.com/rtjoa/polar](https://github.com/rtjoa/polar). Polynomial arithmetic, distributions, moment
  invariants (E[x²] etc.): NRA/NIRA in discrete programs (G1).
- **[maybe]** *Newtonian Program Analysis of Probabilistic Programs.* arXiv
  [2307.09064](https://arxiv.org/abs/2307.09064). 14 benchmarks, 12 from Polar, with nonlinear expectation
  recurrences. Mostly overlaps Polar.
- **[unlikely]** Moosbrugger. *Automated Analysis of Probabilistic Loops.* PhD thesis, TU Wien, 2024.
  [repositum.tuwien.at/handle/20.500.12708/198867](https://repositum.tuwien.at/handle/20.500.12708/198867). Thesis
  covering Amber/Polar; useful only to find program sources.
- **[unlikely]** *Strong Invariants Are Hard: On the Hardness of Strongest Polynomial Invariants for (Probabilistic)
  Programs.* arXiv [2307.10902](https://arxiv.org/abs/2307.10902). Theory, no benchmark set.
- **[unlikely]** arXiv [2602.14573](https://arxiv.org/abs/2602.14573). Came up when searching for Polar; title and
  contents not checked.
- **[unlikely]** Chakarov, Sankaranarayanan. *Expectation Invariants for Probabilistic Program Loops as Fixed
  Points.* SAS 2014.
  [PDF](https://home.cs.colorado.edu/%7Esrirams/papers/sas14-expectations.pdf). Linear/polynomial expectation
  invariants on a small set of loops; old, small.

### Higher moments and cost analysis (G1: NIRA in discrete programs)

- **[maybe]** Kura, Urabe, Hasuo. *Tail Probabilities for Randomized Program Runtimes via Martingales for Higher
  Moments.* TACAS 2019. DOI [10.1007/978-3-030-17465-1_8](https://link.springer.com/chapter/10.1007/978-3-030-17465-1_8),
  arXiv [1811.06779](https://arxiv.org/abs/1811.06779). Higher runtime moments give squared counters with real
  probabilities. No benchmark files found, only the paper.
- **[maybe]** Wang, Hoffmann, Reps. *Central Moment Analysis for Cost Accumulators in Probabilistic Programs.* PLDI
  2021. arXiv [2001.10150](https://arxiv.org/abs/2001.10150),
  [PLDI page](https://pldi21.sigplan.org/details/pldi-2021-papers/37/Central-Moment-Analysis-for-Cost-Accumulators-in-Probabilistic-Programs).
  Same idea as Kura et al. (variance of cost). Artifact not found; Di Wang's thesis
  [CMU-CS-22-109](https://www.csd.cs.cmu.edu/sites/default/files/phd-thesis/CMU-CS-22-109.pdf) may list the programs.
- **[maybe]** Wang, Fu, Goharshady, Chatterjee, Qin, Shi. *Cost Analysis of Nondeterministic Probabilistic
  Programs.* PLDI 2019. DOI 10.1145/3314221.3314581, arXiv [1902.04659](https://arxiv.org/abs/1902.04659). Polynomial
  expected-cost bounds; program list not checked.

### Linear probabilistic programs at scale (scaling, G2 candidates)

- **[useful]** Batz, Chen, Junges, Kaminski, Katoen, Matheja. *Probabilistic Program Verification via Inductive
  Synthesis of Inductive Invariants* (cegispro2). TACAS 2023. DOI
  [10.1007/978-3-031-30820-8_25](https://link.springer.com/chapter/10.1007/978-3-031-30820-8_25), arXiv
  [2205.06152](https://arxiv.org/abs/2205.06152). Code
  [github.com/moves-rwth/cegispro2](https://github.com/moves-rwth/cegispro2), benchmarks in
  `cegispro2/benchmarks/{TACAS23_storm,TACAS23_ABSYNTH,TACAS23_EXIST}`; artifact Zenodo
  [10.5281/zenodo.7507921](https://doi.org/10.5281/zenodo.7507921). tedds `grid` comes from here. Probably mostly
  linear; check the EXIST set for products.
- **[maybe]** Bao, Trivedi, Pathak, Hsu, Roy. *Data-Driven Invariant Learning for Probabilistic Programs* (EXIST).
  CAV 2022. DOI [10.1007/978-3-031-13185-1_3](https://link.springer.com/10.1007/978-3-031-13185-1_3), arXiv
  [2106.05421](https://arxiv.org/abs/2106.05421); IJCAI 2023 extended abstract
  [ijcai.org/proceedings/2023/712](https://ijcai.org/proceedings/2023/712). Benchmarks reachable via cegispro2's
  `TACAS23_EXIST`.
- **[unlikely]** *Piecewise Analysis of Probabilistic Programs via k-Induction.* arXiv
  [2403.17567](https://arxiv.org/abs/2403.17567). Came up next to cegispro2; benchmarks not checked.
- **[unlikely]** *Counterexample-Driven Synthesis for Probabilistic Program Sketches.* arXiv
  [1904.12371](https://arxiv.org/abs/1904.12371). Sketch synthesis, Markov-chain models, not HeyVL-shaped.

### Nonlinear deterministic loops (G5: Int-only nonlinear)

- **[useful]** DIG NLA suite: about 28 Int-only nonlinear loops (division, gcd/lcm, extended gcd, square root,
  geometric series, power sums). [DigBench NLA wiki](https://bitbucket.org/nguyenthanhvuh/digbench/wiki/NLA),
  [DigBench home](https://bitbucket.org/nguyenthanhvuh/digbench/wiki/Home). In SV-COMP as `nla-digbench` and
  `nla-digbench-scaling` (bounded variants; layout not checked, mentioned in
  [sosy-lab/sv-benchmarks#1289](https://github.com/sosy-lab/sv-benchmarks/issues/1289)); termination variants e.g.
  [prodbin-both-t.c](https://struebli.informatik.uni-freiburg.de/svcomp/c/termination-nla/prodbin-both-t.c). The
  classic passification setting (deterministic, Boolean HeyVL).
- **[maybe]** *DrNLA: Extending Verification to Non-linear Programs through Dual Re-writing.* arXiv
  [2306.15584](https://arxiv.org/abs/2306.15584). Describes nla-digbench (28 programs) and uses it.
- **[unlikely]** *Finding Polynomial Loop Invariants.* arXiv [1707.02690](https://arxiv.org/abs/1707.02690).
  Invariant generation; may share the NLA programs.
- **[unlikely]** *Algebraic and Algorithmic Methods for Computing Polynomial Loop Invariants.* arXiv
  [2412.14043](https://arxiv.org/abs/2412.14043); benchmarks
  [github.com/FatemehMohammadi/Algebraic_PolyLoop_Invariants](https://github.com/FatemehMohammadi/Algebraic_PolyLoop_Invariants)
  (deterministic loops only).
- **[unlikely]** *DynamiTe: Dynamic Termination and Non-termination Proofs.* arXiv
  [2010.05747](https://arxiv.org/abs/2010.05747). Uses the termination-NLA programs.
- **[unlikely]** *A Program Instrumentation Framework for Automatic Verification.* arXiv
  [2412.06431](https://arxiv.org/abs/2412.06431). Came up for nla-digbench; not checked.

### Nonlinear arithmetic in SMT-based verification (background for interpreting results)

- **[unlikely]** arXiv [2402.10174](https://arxiv.org/abs/2402.10174) (TU Wien / Certora). Smart-contract
  verification conditions with nonlinear arithmetic; compares the integer encoding against linear and NRA
  overapproximations. Background on why NIA VCs are slow.
- **[unlikely]** *Revisiting Incremental Linearization for Nonlinear Integer Arithmetic.* arXiv
  [2608.04835](https://arxiv.org/abs/2608.04835). QF_NIA solving technique; background only.
- **[unlikely]** StackOverflow, *z3 performance with non linear arithmetic* (Boogie-style queries, `NL_ARITH_ROUNDS`):
  [mirror](https://kiwix.lema.org/stackoverflow.com_en_all_2023-11/questions/12511503/z3-performance-with-non-linear-arithmetic).
  Informal.
- **[unlikely]** *Simplify test suite and Boogie benchmarks in AUFLIA* (SMT-LIB mailing list, 2007):
  [cs.nyu.edu/pipermail/smt-lib/2007/000171.html](https://cs.nyu.edu/pipermail/smt-lib/2007/000171.html).

### Caesar and source of the current benchmarks

- **[unlikely]** Schröer, Batz, Kaminski, Katoen, Matheja. *A Deductive Verification Infrastructure for Probabilistic
  Programs.* OOPSLA 2023. arXiv [2309.07781](https://arxiv.org/abs/2309.07781); artifact Zenodo
  [8146987](https://zenodo.org/records/8146987). The artifact's benchmarks probably match `pgcl/` and `tests/`.
- **[unlikely]** *Caesar: A Deductive Verifier for Probabilistic Programs.* arXiv
  [2605.15827](https://arxiv.org/abs/2605.15827). Five-year report; no benchmarks named in the abstract (full text not
  read).
- **[reference]** Batz, Basgöze, Junges, Katoen. *Scalable Probabilistic Program Verification via Typed Extended
  Decision Diagrams.* arXiv [2606.15043](https://arxiv.org/abs/2606.15043v1). Source of `passify-bench/tedds`
  (see `passify-bench/tedds/README.md`).

## Next steps

1. Translate a few Amber and Polar programs plus a few DIG NLA loops to HeyVL and run
   `probe_all.py` / `features.py` on them (no solving needed for the classification).
2. Check whether the "NIRA → NIRA" local programs are nonlinear only because of Iverson-bracket products.
3. Make a source-level variant of a tedds family with a genuinely nonlinear expectation (e.g. `brp` with an
   expected squared failure count). This keeps program structure fixed and only changes the arithmetic (G1).
