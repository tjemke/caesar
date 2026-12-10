#!/usr/bin/env python3
"""Run one Caesar SMT-LIB dump under several Z3 solver configurations.

usage: smtvar.py Z3DRV DUMP.smt2 OUTCSV --seeds 1,2,3 [--variants a,b] [--timeout S]

The dump is the query as Caesar asserts it (no push, no check-sat). Each
variant appends its own tail (or prefix) so we can compare the incremental
path Caesar uses with the non-incremental one and with added simplifications.
"""

import argparse
import csv
import os
import re
import subprocess
import time

PREAMBLE = (
    "(then simplify propagate-values"
    " (using-params ctx-simplify :max_depth 30 :max_steps 5000000)"
    " (using-params simplify :pull_cheap_ite true :push_ite_arith false"
    " :local_ctx true :local_ctx_limit 10000000 :hoist_ite true)"
    " solve-eqs elim-uncnstr)"
)

# name -> (prefix, suffix)
VARIANTS: dict[str, tuple[str, str]] = {
    # what Caesar does: push before the first check -> combined solver in
    # incremental mode -> smt_solver (CFG_LOGIC, asserted_formulas only)
    "inc": ("", "(push)\n(check-sat)\n"),
    # no push -> combined solver stays non-incremental -> default tactic
    "noninc": ("", "(check-sat)\n"),
    # smt tactic alone: smt core with CFG_AUTO setup, no tactic preprocessing
    "smt_tactic": ("", "(check-sat-using smt)\n"),
    # the default tactic's fallback branch: simplify + preamble + smt
    "preamble_smt": ("", f"(check-sat-using (then {PREAMBLE} smt))\n"),
    # incremental, but with incremental-safe simplifiers in front
    "inc_simp_solve_eqs": (
        "(set-simplifier (then propagate-values solve-eqs))\n",
        "(push)\n(check-sat)\n",
    ),
    "inc_simp_full": (
        "(set-simplifier (then propagate-values solve-eqs elim-unconstrained))\n",
        "(push)\n(check-sat)\n",
    ),
    "inc_simp_dom": (
        "(set-simplifier (then propagate-values dom-simplify solve-eqs"
        " elim-unconstrained))\n",
        "(push)\n(check-sat)\n",
    ),
    # incremental with the preamble applied up front as a one-shot tactic and
    # the result re-asserted (done by the caller via apply; see mkpre.sh)
}


# preamble steps as in mk_preamble_tactic (qflia_tactic.cpp), for ablation
STEPS: dict[str, str] = {
    "simp": "simplify",
    "pv": "propagate-values",
    "ctx": "(using-params ctx-simplify :max_depth 30 :max_steps 5000000)",
    "pullite": "(using-params simplify :pull_cheap_ite true :push_ite_arith false"
    " :local_ctx true :local_ctx_limit 10000000 :hoist_ite true)",
    "se": "solve-eqs",
    # its params live in the global tactic module, set via L2C_OPTS below
    "l2c": "lia2card",
    "eu": "elim-uncnstr",
}
L2C_OPTS = (
    "(set-option :tactic.lia2card.max_range 1)\n"
    "(set-option :tactic.lia2card.max_ite_nesting 1)\n"
)
VARIANTS["pre_full"] = (
    L2C_OPTS,
    "(check-sat-using (then " + " ".join(STEPS.values()) + " smt))\n",
)
for k in STEPS:
    rest = " ".join(v for kk, v in STEPS.items() if kk != k)
    VARIANTS[f"drop_{k}"] = (L2C_OPTS, f"(check-sat-using (then {rest} smt))\n")
    VARIANTS[f"only_{k}"] = (L2C_OPTS, f"(check-sat-using (then {STEPS[k]} smt))\n")


def run_variant(
    z3drv: str, dump: str, name: str, seed: int, timeout: int, tmpdir: str
) -> tuple[str, float]:
    prefix, suffix = VARIANTS[name]
    body = open(dump).read()
    # the dump starts with set-option lines; a set-simplifier must come after
    # them but before any declaration/assertion
    lines = body.split("\n")
    opts = [ln for ln in lines if ln.startswith("(set-option")]
    rest = [ln for ln in lines if not ln.startswith("(set-option")]
    text = (
        "\n".join(opts)
        + f"\n(set-option :smt.random_seed {seed})\n"
        + f"(set-option :timeout {timeout * 1000})\n"
        + prefix
        + "\n".join(rest)
        + "\n"
        + suffix
    )
    path = os.path.join(tmpdir, f"{os.path.basename(dump)}.{name}.{seed}.smt2")
    with open(path, "w") as f:
        f.write(text)
    t0 = time.monotonic()
    try:
        p = subprocess.run(
            [z3drv, path], capture_output=True, text=True, timeout=timeout + 30
        )
        out = (p.stdout + p.stderr).strip()
    except subprocess.TimeoutExpired:
        out = "killed"
    wall = time.monotonic() - t0
    m = re.findall(r"^(sat|unsat|unknown)$", out, re.M)
    res = m[-1] if m else ("killed" if out == "killed" else "error:" + out[-200:])
    os.remove(path)
    return res, wall


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("z3drv")
    ap.add_argument("dump")
    ap.add_argument("csv")
    ap.add_argument("--seeds", default="1")
    ap.add_argument("--variants", default="inc,noninc")
    ap.add_argument("--timeout", type=int, default=60)
    ap.add_argument("--tmpdir", default=os.environ.get("TMPDIR", "/tmp"))
    args = ap.parse_args()
    seeds = [int(s) for s in args.seeds.split(",")]
    variants = [v for v in args.variants.split(",") if v]
    new = not os.path.exists(args.csv)
    with open(args.csv, "a", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["dump", "variant", "seed", "result", "wall_s"])
        for seed in seeds:
            for v in variants:
                res, wall = run_variant(
                    args.z3drv, args.dump, v, seed, args.timeout, args.tmpdir
                )
                w.writerow([os.path.basename(args.dump), v, seed, res, f"{wall:.3f}"])
                f.flush()


if __name__ == "__main__":
    main()
