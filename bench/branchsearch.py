#!/usr/bin/env python3
# /// script
# requires-python = ">=3.13"
# dependencies = [
#     "scipy>=1.18.1",
# ]
# ///
"""Naive search over branchgen.py's parameters for programs where one caesar
mode beats the other.

Usage:
  python3 branchsearch.py <path/to/caesar> [--samples 40] [--climb 40]
        [--objective no-passify|passify|balanced|crossover|equal|sobol [--target S] [--ladder 1,2,...]]
        [--minutes M]   (equal: run time budget, e.g. 600 for a night)
  uv run branchsearch.py ...   (same, with the locked dependencies; sobol needs scipy)
        [--end-passify "<branchgen args>"] [--end-no-passify "<branchgen args>"]
        [--timeout 20] [--search-seed 0]
        [--start "<branchgen args>"] [--space key=v1,v2,...]...
        [--confirm K [--z3-seeds 1,2,3] [--hyperfine 5]] [--out DIR]

Search:
  1. evaluate the --start config (if given) and --samples random configs drawn
     from the parameter space,
  2. hill-climb --climb evaluations from the best config found so far: change
     one or two parameters to a neighbouring value of their list (sometimes a
     random one) and keep the change if the score did not get worse; with
     --jobs N, each round tries N such mutations in parallel and moves to the
     best of them,
  3. optionally (--confirm K) re-measure the K best configs with hyperfine across
     --z3-seeds via branchrun.py's machinery, so a single lucky/unlucky Z3 run
     does not decide the ranking.

Score, depending on --objective:
  no-passify  log2(t_passify / t_no_passify): programs where --no-passify wins
              (default)
  passify     the negation: programs where passify wins
  balanced    programs that are slow in *both* modes with about equal times.
              The search then runs over program *shapes* (every parameter but
              units). Each shape is grown along --ladder (units 1, 2, 3, 4, 6, ...)
              until its slower mode takes at least --target seconds, and is
              scored there by  -|log2(t_passify / t_no_passify)|  (0 = equal,
              -1 = 2x apart). A shape that never gets there (too cheap even at
              the last rung, or a run times out / exceeds --max-assigns first)
              ranks below every shape that did, ordered by how close its slower
              mode came to the target, which steers the climb towards bigger
              programs. Pick --timeout well above --target (default target:
              timeout / 3). Without the ladder nearly every random config is
              either trivial (startup noise, nothing to compare) or times out.
  crossover   bisection between the two sides of the spectrum. Endpoint A is
              a shape where passify is much faster, endpoint B one where
              --no-passify is (given with --end-passify / --end-no-passify, or
              taken as the two extremes of --samples random shapes). Every
              parameter is interpolated linearly from A (t=0) to B (t=1); the
              *_ratio parameters stay continuous, integers are rounded,
              gen_seed and coproc are pinned to one endpoint's value. The
              endpoints are grown along the size ladder like balanced shapes;
              the whole path is then measured at ONE size (--cross-units,
              default: the larger of the two endpoint sizes where the slower
              mode reached --target or a run timed out), because which mode
              wins also depends on the size (substituted terms grow
              exponentially with program length). At each point the sign of
              s = log2(t_passify / t_no_passify)  says which mode wins (known
              also if exactly one mode timed out). Every round evaluates --jobs points inside
              the current interval [lo, hi] and keeps the sub-interval where s
              changes sign, for --rounds rounds or until the interval is a
              single discrete step (an integer parameter jumping). Each round
              shrinks the interval by a factor of jobs + 1. Results:
              crossover.csv (all points on the path, ordered by t) and a top
              list of the points closest to s = 0, which --confirm re-measures.
  equal       long-running search for programs where both modes take about
              --target seconds (meant for --minutes, e.g. overnight). Score
                -(|log2(t_passify / t_no_passify)| + max(0, |log2(t_slow / target)| - log2 band))
              i.e. 0 = equal times with the slower mode within --target / --band
              .. --target * --band. Restarts cycle through bisections between a
              measured passify-wins and a --no-passify-wins point (all
              parameters interpolated, ratios continuously, units geometrically),
              fresh random shapes, and the best points so far; after each it
              refines locally with continuous steps (ratios, units by any
              integer) until the score is within --good of 0 or --patience
              rounds bring no improvement. Candidates that could become the best
              are re-measured --repeats times (median per mode). Every
              measurement is ranked at the end; also printed: the best program
              per family (same integer parameters, gen_seed and coproc), and
              equal-top.csv. Ctrl-C prints the results so far.
  sobol       no search: a dataset for analysing which parameters decide the
              winner. Every parameter but units is drawn from a scrambled Sobol
              sequence (--samples points, rounded up to a power of two; seeded
              by --search-seed): ratios continuously between the min and max of
              their --space list, all other parameters (gen_seed included)
              uniformly from their list. Each point is grown along --ladder
              like a balanced shape and every rung lands in search.csv, so
              the size effect within a shape can be read off as well. Defaults
              that differ here: const_ratio 0..0.5 and the ladder starts at
              units=2 (above that / below that most runs are too quick to time).
              repair() still clips depth to path_len and nondet_ratio to
              1 - flip_ratio, so those two are not exactly uniform; the CSV
              has the values actually run. A prefix of the run (Ctrl-C) is
              still a balanced sample, as points are evaluated in order.
              Needs scipy (uv run branchsearch.py ... uses the lockfile).
              Sampling refinements (sobol only):
                * gen_seed is not sampled from its list: every point gets
                  its own seed (search_seed * 10^6 + point index), so shapes
                  share no program skeletons, and another --search-seed
                  gives a disjoint set (use one as a holdout).
                * --skip-trivial P,S: rungs with passify_log2 < P and
                  subst_log2 < S (static, from the program text) are not
                  run; the ladder moves on. Default 6.5,12 skipped 37% of
                  the runs of a sobol search and lost 0.5% of the runs where
                  a mode took >= 0.5s. "none" runs every rung.
                * --boundary N: after the ladder phase, N more points at a
                  fixed size whose heuristic_d lies in --boundary-band
                  (default 8,14, around the passify threshold ~11), from a
                  separate Sobol sequence; phase "boundary/u<units>".
                  Reweight before pooling them with the ladder phase.
                * noise: runs where both modes finished, the slower took
                  >= 0.5s and they are less than --noise-band apart are
                  re-measured to --repeats runs per mode (median).
                * censoring: if exactly one mode timed out (not out of
                  memory, which a longer timeout does not fix) and the
                  other took >= --recheck-min seconds, the timed-out mode
                  is re-run once with --recheck-timeout; column rechecked.
              Use a fresh --out: the CSV columns differ from older runs.
For no-passify/passify, timed-out runs count as --timeout seconds (the score is
then a lower bound) and times are floored at 0.05s against startup noise. A run
counts as timed out whenever caesar gives no verdict (it reports timeouts as
"Timed out ..." or as "error: Interrupted"; running out of --mem, which is how
--no-passify usually fails, counts the same);
configs where both modes time out are excluded. Configs with more than
--max-assigns assignments in the program text are skipped without running
caesar.

Three different seeds are in play, keep them apart:
  --search-seed   this script's RNG (which configs get sampled/mutated)
  gen_seed        a search *parameter*: branchgen.py's --gen-seed (the program)
  --z3-seeds      caesar --z3-seed values, only used by --confirm

Parameter space (override any entry with --space key=v1,v2,..., e.g.
--space depth=2,3 --space const_ratio=0.5,0.75):
"""

import argparse
import csv
import math
import os
import random
import re
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.dont_write_bytecode = True  # no __pycache__ in the repo from importing the siblings
import branchgen  # noqa: E402
import branchrun  # noqa: E402

# key -> (branchgen flag, candidate values). Flags without a value (coproc) use bools.
SPACE = {
    "units": ("--units", [5, 10, 20, 30, 40]),
    "path_len": ("--path-len", [2, 4, 6, 8]),
    "branch_ratio": ("--branch-ratio", [0, 0.25, 0.5, 0.75, 1]),
    "depth": ("--depth", [1, 2, 3, 4]),
    "vars": ("--vars", [2, 3, 6, 10, 16]),
    "dup": ("--dup", [0, 1, 2]),
    "touch": ("--touch", [0, 1, 2, 4]),
    "const_ratio": ("--const-ratio", [0, 0.25, 0.5, 0.75]),
    "copy_ratio": ("--copy-ratio", [0, 0.2, 0.4]),
    "flip_ratio": ("--flip-ratio", [0, 0.5, 1]),
    "nondet_ratio": ("--nondet-ratio", [0, 0.5]),
    "coproc": ("--coproc", [False, True]),
    "gen_seed": ("--gen-seed", [0, 1, 2, 3, 4]),
}
__doc__ += "\n".join(f"  {k:13} {v[1]}" for k, v in SPACE.items()) + "\n"

FLAG_TO_KEY = {flag: k for k, (flag, _) in SPACE.items()}
# branchgen's `// stat` lines that go into search.csv: measured on the program
# text, so (unlike the SPACE parameters) available for any program
CODE_STATS = [
    "assigns",
    "branches",
    "ifs",
    "flips",
    "nondets",
    "max_depth",
    "paths",
    "written_vars",
    "max_writes_per_var",
    "max_ssa_per_var",
    "total_ssa",
    "joins",
    "const_assigns",
    "copy_assigns",
    "expr_assigns",
    "expr_operands",
    "subst_log2",
    "passify_log2",
    "heuristic_d",
]
FLOOR = 0.05
MODES = ["passify", "--no-passify"]


def out_of_memory(verdict):
    """caesar's --mem limit (how --no-passify usually fails); a longer timeout
    does not help there."""
    return "memory" in verdict.lower()
LADDER = [1, 2, 3, 4, 6, 8, 11, 16, 23, 32, 45, 64, 91, 128, 181]
UNREACHED = -100.0  # balanced: shapes that never reach --target rank below all others
# sobol: --space defaults that differ from SPACE (from an overnight equal search:
# const_ratio > 0.5 gave 80% runs under 0.25s in both modes)
SOBOL_SPACE = {"const_ratio": [0, 0.5]}


def parse_value(s):
    if s in ("true", "false", "True", "False"):
        return s.lower() == "true"
    return float(s) if "." in s else int(s)


def repair(cfg):
    """Make a config valid for branchgen (clip instead of rejecting)."""
    cfg = dict(cfg)
    cfg["depth"] = min(cfg["depth"], cfg["path_len"])
    # floor, not round: rounding 1 - 0.8154 to 0.185 left the sum above 1
    # and branchgen rejected the config
    rest = lambda x: math.floor(round((1 - x) * 10**4, 6)) / 10**4  # noqa: E731
    if cfg["const_ratio"] + cfg["copy_ratio"] > 1:
        cfg["copy_ratio"] = rest(cfg["const_ratio"])
    if cfg["flip_ratio"] + cfg["nondet_ratio"] > 1:
        cfg["nondet_ratio"] = rest(cfg["flip_ratio"])
    return cfg


def to_args(cfg, skip=()):
    args = []
    for k, (flag, _) in SPACE.items():
        if k in skip:
            continue
        v = cfg[k]
        if isinstance(v, bool):
            args += [flag] if v else []
        else:
            args += [flag, str(v)]
    return args


def key(cfg):
    return tuple(cfg[k] for k in SPACE)


def describe(cfg):
    return " ".join(to_args(cfg))


RATIO_KEYS = [k for k in SPACE if k.endswith("_ratio")]
PINNED = ("gen_seed", "coproc")  # interpolating these would just swap programs


def interp(a, b, t):
    """Config at position t on the straight line from config a (t=0) to b (t=1)."""
    c = {}
    for k in SPACE:
        if k in PINNED or isinstance(a[k], bool):
            c[k] = a[k]
        elif k in RATIO_KEYS:
            c[k] = round(a[k] + t * (b[k] - a[k]), 4)
        else:
            c[k] = int(round(a[k] + t * (b[k] - a[k])))
    return repair(c)


def signed(r):
    """log2(t_passify / t_no_passify) of a run record; timeouts count as --timeout."""
    return math.log2(max(r["t_passify"], FLOOR) / max(r["t_no_passify"], FLOOR))


def from_args(argstr):
    """Config from a branchgen argument string (unset params get branchgen's defaults)."""
    a = branchgen.parser().parse_args(argstr.split())
    cfg = {}
    for k, (flag, _) in SPACE.items():
        cfg[k] = getattr(a, flag.lstrip("-").replace("-", "_"))
    return repair(cfg)


class Search:
    def __init__(self, a, space):
        self.a = a
        self.space = space
        self.rng = random.Random(a.search_seed)
        self.cache = {}
        self.shapes = {}  # balanced: shape key -> result at its final ladder rung
        self.lock = threading.RLock()  # cache, shapes, counter, CSV and stdout
        self.n = 0
        self.total = None  # sobol: distinct shapes to evaluate, for the progress line
        self.t0 = time.monotonic()
        os.makedirs(a.out, exist_ok=True)
        self.csv_path = os.path.join(a.out, "search.csv")
        self.fh = open(self.csv_path, "a", newline="")
        self.w = None

    def random_cfg(self):
        return repair({k: self.rng.choice(vals) for k, (_, vals) in self.space.items()})

    def mutate(self, cfg):
        cfg = dict(cfg)
        # balanced: units is set by the size ladder, not searched
        fixed = ("units",) if self.laddered() else ()
        for k in self.rng.sample(
            [k for k in self.space if len(self.space[k][1]) > 1 and k not in fixed],
            self.rng.choice([1, 1, 2]),
        ):
            vals = self.space[k][1]
            if self.rng.random() < 0.2 or cfg[k] not in vals:
                cfg[k] = self.rng.choice(vals)
            else:
                i = vals.index(cfg[k]) + self.rng.choice([-1, 1])
                cfg[k] = vals[max(0, min(len(vals) - 1, i))]
        return repair(cfg)

    def score(self, tp, tn):
        if self.laddered():  # per rung; the shape score is set in evaluate()
            return -abs(math.log2(max(tp, FLOOR) / max(tn, FLOOR)))
        s = math.log2(max(tp, FLOOR) / max(tn, FLOOR))
        return s if self.a.objective == "no-passify" else -s

    def laddered(self):
        return self.a.objective in ("balanced", "crossover", "equal", "sobol")

    def evaluate(self, cfg, phase):
        if not self.laddered():
            return self.run_cfg(cfg, phase)
        # Size ladder: the shape (all params but units) decides the ratio of the
        # two modes, the size decides the runtime. Grow units until one mode
        # reaches --target seconds or a run times out / gets too big; the shape
        # is judged at the largest size where both modes finished.
        k = self.eval_key(cfg)
        with self.lock:
            if k in self.shapes:
                return self.shapes[k]
        last, reached, stop = None, False, None
        for u in self.a.ladder:
            r = self.run_cfg(dict(cfg, units=u), f"{phase}/u{u}")
            if r is not None and r.get("skipped"):  # predicted trivial: next rung
                continue
            if r is None or r["excluded"]:
                stop = r
                break
            last = r
            if max(r["t_passify"], r["t_no_passify"]) >= self.a.target:
                reached = True
                break
        # Which mode wins at (about) --target: from the final rung, or from the
        # rung where exactly one mode timed out before the target was reached
        # (then the winner is clear, the ratio a lower bound).
        decisive = None
        if (
            stop
            and not reached
            and (
                branchrun.finished(stop["v_passify"])
                != branchrun.finished(stop["v_no_passify"])
            )
        ):
            decisive = stop
        elif last:
            decisive = last
        if last is None:  # not even the smallest rung finished in both modes
            shape = None
            if decisive:  # ...but one mode clearly wins: usable for crossover
                shape = dict(
                    decisive,
                    reached=False,
                    excluded=True,
                    signed=signed(decisive),
                    score=UNREACHED,
                    decisive=decisive,
                )
            with self.lock:
                self.shapes[k] = shape
            self.progress()
            return shape
        slow = max(last["t_passify"], last["t_no_passify"])
        shape = dict(
            last,
            reached=reached,
            signed=signed(decisive),
            score=last["score"] if reached else UNREACHED + math.log2(max(slow, FLOOR)),
        )
        with self.lock:
            self.shapes[k] = shape
        shape["decisive"] = decisive
        self.log(
            f"    shape {'reached' if reached else 'did NOT reach'} --target {self.a.target:g}s"
            f" at units={last['cfg']['units']}: score {shape['score']:+.2f}; at units="
            f"{decisive['cfg']['units']} passify {decisive['t_passify']:.2f}s no-passify "
            f"{decisive['t_no_passify']:.2f}s, log2 ratio {shape['signed']:+.2f}"
            f"  {describe(dict(cfg, units=0))}"
        )
        self.progress()
        return shape

    def progress(self):
        """sobol: shapes done out of the total, with a naive linear ETA."""
        if not self.total:
            return
        with self.lock:
            done = len(self.shapes)
        el = time.monotonic() - self.t0
        eta = el / done * (self.total - done)
        hm = lambda t: f"{int(t // 3600)}h{int(t % 3600 // 60):02d}m"
        self.log(
            f"    progress: {done}/{self.total} shapes ({100 * done / self.total:.1f}%), "
            f"elapsed {hm(el)}, eta {hm(eta)}"
        )

    def eval_key(self, cfg):
        """What evaluate() deduplicates on: the shape for balanced, else the config."""
        return key(dict(cfg, units=None)) if self.laddered() else key(cfg)

    def log(self, msg):
        with self.lock:
            print(msg, flush=True)

    def run_cfg(self, cfg, phase, repeats=1):
        """Measure both modes once (or the median of `repeats` runs each; that
        re-measures a config even if it is cached, and replaces the cache entry)."""
        k = key(cfg)
        with self.lock:
            if k in self.cache and repeats == 1:
                return self.cache[k]
            self.n += 1
            n = self.n  # local: other workers move self.n on
        a = self.a
        try:
            prog = branchrun.gen(to_args(cfg))
        except subprocess.CalledProcessError as e:
            with self.lock:
                self.cache[k] = None
            self.log(f"[{n}] invalid: {describe(cfg)}: {e.stderr.strip()}")
            return None
        st = branchrun.static_stats(prog)
        if int(st["assigns"]) > a.max_assigns:
            with self.lock:
                self.cache[k] = None
            self.log(
                f"[{n}] skip ({st['assigns']} assigns > --max-assigns): {describe(cfg)}"
            )
            return None
        if a.objective == "sobol" and a.skip_trivial:
            sp, ss = a.skip_trivial
            if float(st["passify_log2"]) < sp and float(st["subst_log2"]) < ss:
                r = dict(cfg=cfg, skipped=True)
                with self.lock:
                    self.cache[k] = r
                self.log(
                    f"[{n}] skip (predicted trivial: passify_log2 {st['passify_log2']}, "
                    f"subst_log2 {st['subst_log2']}): {describe(cfg)}"
                )
                return r
        name = f"s{n:04d}_" + re.search(r"proc (\w+)\(", prog).group(1)
        path = os.path.join(a.out, f"{name}.heyvl")
        with open(path, "w") as f:
            f.write(prog)

        def measure(mode, count, to):
            runs = []
            for _ in range(count):
                dt, verdict, (mmax, _, _) = branchrun.run(a.caesar, path, mode, None, to)
                timed_out = not branchrun.finished(verdict)
                runs.append((to if timed_out else dt, verdict, timed_out, mmax))
                if timed_out:  # no point in waiting for the timeout again
                    break
            return runs

        median = lambda runs: sorted(runs, key=lambda x: x[0])[len(runs) // 2]  # noqa: E731
        runs = {mode: measure(mode, repeats, a.timeout) for mode in MODES}
        rechecked = ""
        if a.objective == "sobol":
            (tp, _, top, _), (tn, _, ton, _) = (median(runs[m]) for m in MODES)
            close = abs(math.log2(max(tp, FLOOR) / max(tn, FLOOR))) < math.log2(a.noise_band)
            if not (top or ton) and max(tp, tn) >= 0.5 and close:
                # the winner is within noise: more runs, median
                for mode in MODES:
                    runs[mode] += measure(mode, a.repeats - len(runs[mode]), a.timeout)
            elif top != ton and a.recheck_timeout > a.timeout:
                # one mode timed out while the other took long: is it just slower?
                out_mode, t_other = ("passify", tn) if top else ("--no-passify", tp)
                if t_other >= a.recheck_min and not out_of_memory(median(runs[out_mode])[1]):
                    runs[out_mode] = measure(out_mode, 1, a.recheck_timeout)
                    rechecked = out_mode
        res = {mode: median(rs) for mode, rs in runs.items()}
        if a.objective == "sobol":
            repeats = max(len(rs) for rs in runs.values())
        (tp, vp, top, ssa_meas), (tn, vn, ton, _) = res["passify"], res["--no-passify"]
        # "excluded": not comparable, never counts as best / as an improvement
        excluded = (top or ton) if self.laddered() else (top and ton)
        both_out = top and ton
        sc = 0.0 if excluded else self.score(tp, tn)
        r = dict(
            cfg=cfg,
            path=path,
            score=sc,
            t_passify=tp,
            t_no_passify=tn,
            v_passify=vp,
            v_no_passify=vn,
            excluded=excluded,
            repeats=repeats,
        )
        row = dict(
            n=n,
            phase=phase,
            repeats=repeats,
            score=f"{sc:.3f}",
            t_passify=f"{tp:.3f}",
            t_no_passify=f"{tn:.3f}",
            passify_timed_out=top,
            no_passify_timed_out=ton,
            v_passify=vp,
            v_no_passify=vn,
            ssa_meas_max=ssa_meas,
            file=path,
            genargs=describe(cfg),
            **{k2: cfg[k2] for k2 in SPACE},
            **{s: st[s] for s in CODE_STATS},
            **({"rechecked": rechecked} if a.objective == "sobol" else {}),
        )
        mark = (
            (" (both timed out)" if both_out else " (timed out, excluded)")
            if excluded
            else ""
        )
        with self.lock:
            self.cache[k] = r
            if self.w is None:
                self.w = csv.DictWriter(self.fh, fieldnames=list(row))
                if self.fh.tell() == 0:
                    self.w.writeheader()
            self.w.writerow(row)
            self.fh.flush()
            print(
                f"[{n}] {phase:6} score={sc:+6.2f}  passify {tp:6.2f}s{'*' if top else ' '} "
                f"no-passify {tn:6.2f}s{'*' if ton else ' '}{mark}  {describe(cfg)}",
                flush=True,
            )
        return r

    def best(self, k=1):
        pool = self.shapes if self.laddered() else self.cache
        with self.lock:
            rs = [r for r in pool.values() if r and not r["excluded"]]
        return sorted(rs, key=lambda r: -r["score"])[:k]


class _Done(Exception):
    """crossover finished; skip the sampling/climbing of the other objectives."""


def rung_signed(r):
    """Sign information of a single run record, or None if not comparable."""
    if r is None or not (
        branchrun.finished(r["v_passify"]) or branchrun.finished(r["v_no_passify"])
    ):
        return None
    return signed(r)


def crossover(a, s, run_batch):
    known = lambda r: r is not None and r.get("signed") is not None  # noqa: E731

    # 1. endpoints, each grown along the size ladder
    ends = {}
    if a.end_passify:
        ends["A"] = from_args(a.end_passify)
    if a.end_no_passify:
        ends["B"] = from_args(a.end_no_passify)
    if len(ends) < 2:
        rs = [
            r
            for r in run_batch([s.random_cfg() for _ in range(a.samples)], "random")
            if known(r)
        ]
        if not rs:
            sys.exit(
                "no random shape gave a usable measurement; raise --timeout or --samples"
            )
        rs.sort(key=lambda r: r["signed"])
        ends.setdefault("A", rs[0]["cfg"])
        ends.setdefault("B", rs[-1]["cfg"])
    A, B = ends["A"], ends["B"]

    # 2. pin gen_seed/coproc to one endpoint's values; the pinned endpoints must
    #    still lie on opposite sides
    pair = None
    for a_, b_ in [
        (A, B),
        (A, dict(B, **{k: A[k] for k in PINNED})),
        (dict(A, **{k: B[k] for k in PINNED}), B),
    ]:
        if any(a_[k] != b_[k] for k in PINNED):
            continue
        ra, rb = run_batch([a_, b_], "end")
        if known(ra) and known(rb) and ra["signed"] < 0 < rb["signed"]:
            pair = (a_, b_, ra, rb)
            break
        s.log(
            f"endpoint pair not on opposite sides: {ra and ra.get('signed')} / {rb and rb.get('signed')}"
        )
    if pair is None:
        sys.exit(
            "could not find endpoints with passify winning at one and --no-passify at the other "
            "(with gen_seed/coproc pinned); give them with --end-passify / --end-no-passify"
        )
    A, B, ra, rb = pair

    # 3. one size for the whole path, then make sure the endpoints still disagree there
    U = a.cross_units or max(
        ra["decisive"]["cfg"]["units"], rb["decisive"]["cfg"]["units"]
    )
    A, B = dict(A, units=U), dict(B, units=U)
    ra, rb = run_batch([A, B], "end", fixed_size=True)
    sa, sb = rung_signed(ra), rung_signed(rb)
    if sa is None or sb is None or not sa < 0 < sb:
        sys.exit(
            f"at --cross-units {U} the endpoints do not lie on opposite sides "
            f"(log2 ratios {sa} / {sb}); try another --cross-units"
        )
    s.log(
        f"\ncrossover at units={U} between\n"
        f"  A (t=0, passify {2**-sa:.1f}x faster):     {describe(A)}\n"
        f"  B (t=1, --no-passify {2**sb:.1f}x faster): {describe(B)}"
    )

    # 4. bisection (N-section with --jobs points per round)
    points = {0.0: ra, 1.0: rb}
    lo, hi = 0.0, 1.0
    for rnd in range(a.rounds):
        n = max(1, a.jobs)
        ts = [lo + (hi - lo) * i / (n + 1) for i in range(1, n + 1)]
        cfgs = [dict(interp(A, B, t), units=U) for t in ts]
        ends_k = (
            key(dict(interp(A, B, lo), units=U)),
            key(dict(interp(A, B, hi), units=U)),
        )
        if all(key(c) in ends_k for c in cfgs):
            s.log("interval is a single discrete step, stopping")
            break
        run_batch(cfgs, f"bisect{rnd}", fixed_size=True)
        for t, c in zip(ts, cfgs):
            points[t] = s.cache.get(key(c))
        # new interval: first sign change from passify-wins to no-passify-wins
        seq = [(t, rung_signed(points[t])) for t in sorted(points) if lo <= t <= hi]
        seq = [(t, v) for t, v in seq if v is not None]
        for (t0, v0), (t1, v1) in zip(seq, seq[1:]):
            if v0 < 0 <= v1:
                lo, hi = t0, t1
                break
        s.log(
            f"round {rnd}: interval t in [{lo:.4f}, {hi:.4f}]  "
            f"log2 ratio {rung_signed(points[lo]):+.2f} .. {rung_signed(points[hi]):+.2f}"
        )

    # 5. report the path
    path = os.path.join(a.out, "crossover.csv")
    with open(path, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(
            [
                "t",
                "units",
                "log2_tp_over_tn",
                "t_passify",
                "t_no_passify",
                "v_passify",
                "v_no_passify",
                "file",
                "genargs",
            ]
        )
        for t in sorted(points):
            r, v = points[t], rung_signed(points[t])
            if r is None:
                w.writerow(
                    [
                        f"{t:.5f}",
                        U,
                        "",
                        "",
                        "",
                        "",
                        "",
                        "",
                        describe(dict(interp(A, B, t), units=U)),
                    ]
                )
                continue
            w.writerow(
                [
                    f"{t:.5f}",
                    U,
                    "" if v is None else f"{v:.3f}",
                    f"{r['t_passify']:.3f}",
                    f"{r['t_no_passify']:.3f}",
                    r["v_passify"],
                    r["v_no_passify"],
                    r["path"],
                    describe(r["cfg"]),
                ]
            )
    print(
        f"\npath from A (t=0) to B (t=1) at units={U}, log2(t_passify / t_no_passify), * = timed out:"
    )
    for t in sorted(points):
        r, v = points[t], rung_signed(points[t])
        if v is None:
            print(f"  t={t:.4f}  (no measurement)")
            continue
        sp = "*" if not branchrun.finished(r["v_passify"]) else " "
        sn = "*" if not branchrun.finished(r["v_no_passify"]) else " "
        print(
            f"  t={t:.4f}  {v:+6.2f}  passify {r['t_passify']:6.2f}s{sp} no-passify {r['t_no_passify']:6.2f}s{sn}"
        )
    clo, chi = interp(A, B, lo), interp(A, B, hi)
    diff = [
        f"{k}: {clo[k]} -> {chi[k]}" for k in SPACE if k != "units" and clo[k] != chi[k]
    ]
    print(
        f"final interval t in [{lo:.4f}, {hi:.4f}]; parameters that still differ: {', '.join(diff) or 'none'}"
    )
    print(f"path written to {path}")

    # points on the path ranked by closeness to equal runtime; timeouts last
    ranked = []
    for t, r in points.items():
        v = rung_signed(r)
        if v is None:
            continue
        both = branchrun.finished(r["v_passify"]) and branchrun.finished(
            r["v_no_passify"]
        )
        ranked.append(dict(r, score=-abs(v) if both else UNREACHED - abs(v)))
    return sorted(ranked, key=lambda r: -r["score"])


# equal: how strongly each parameter gets picked for a nudge
NUDGE_WEIGHT = {
    "units": 3,
    "gen_seed": 0.5,
    "coproc": 0.3,
    **{k: 2 for k in RATIO_KEYS},
}


def equal_score(a, r):
    """equal: -(|log2 time ratio| + how far the slower mode is outside the
    --band around --target, in log2 units); 0 = equal times inside the band.
    None if both modes timed out."""
    if r is None:
        return None
    fp, fn = branchrun.finished(r["v_passify"]), branchrun.finished(r["v_no_passify"])
    if not (fp or fn):
        return None
    tp, tn = max(r["t_passify"], FLOOR), max(r["t_no_passify"], FLOOR)
    off = max(0.0, abs(math.log2(max(tp, tn) / a.target)) - math.log2(a.band))
    return -(abs(math.log2(tp / tn)) + off)


def family(cfg):
    """equal: what stays fixed while refining ratios and units."""
    return tuple(cfg[k] for k in SPACE if k != "units" and k not in RATIO_KEYS)


def equal(a, s, run_batch):
    """Search for programs where both modes take about --target seconds.
    Cycles through three kinds of restarts until --minutes / --climb run out:
      fresh   sample new shapes along the size ladder (all rungs are kept as data)
      bisect  pick a measured point where passify wins and one where --no-passify
              wins, interpolate *all* parameters between them (ratios continuous,
              units geometrically, gen_seed/coproc from one end) and bisect on
              which mode wins
      archive start from one of the best points found so far
    and after each, refine locally: nudge one or two parameters (ratios by a
    continuous step, units by a relative step), move when the score improves.
    Every measurement ever made is ranked at the end."""
    rng = s.rng
    deadline = time.time() + a.minutes * 60 if a.minutes else None
    limit = None if a.minutes else a.climb  # evaluations (re-measurements count too)
    bounds = {
        k: (min(v), max(v))
        for k, (_, v) in s.space.items()
        if not isinstance(v[0], bool)
    }
    bounds["units"] = (1, max(max(a.ladder), bounds["units"][1]))
    keys = [k for k, (_, v) in s.space.items() if len(set(v)) > 1 or k == "units"]
    weights = [NUDGE_WEIGHT.get(k, 1) for k in keys]
    best = None

    def out_of_time():
        return (deadline and time.time() > deadline) or (limit and s.n >= limit)

    def archive():
        """Every measured config with its score (from the shared cache)."""
        with s.lock:
            rs = [r for r in s.cache.values() if r]
        out = []
        for r in rs:
            e = equal_score(a, r)
            if e is not None:
                out.append(dict(r, escore=e))
        return out

    def nudge(cfg, sigma):
        cfg = dict(cfg)
        for k in set(rng.choices(keys, weights, k=rng.choice([1, 1, 2]))):
            v = cfg[k]
            if isinstance(v, bool):
                cfg[k] = not v
            elif k == "gen_seed":
                cfg[k] = rng.choice([x for x in s.space[k][1] if x != v] or [v])
            elif k in RATIO_KEYS:
                lo, hi = bounds[k]
                cfg[k] = round(min(hi, max(lo, v + rng.gauss(0, sigma * (hi - lo)))), 4)
            elif k == "units":  # relative steps: runtime grows with size
                lo, hi = bounds[k]
                u = round(v * math.exp(rng.gauss(0, sigma)))
                if u == v:
                    u = v + rng.choice([-1, 1])
                cfg[k] = min(hi, max(lo, u))
            else:
                lo, hi = bounds[k]
                cfg[k] = min(hi, max(lo, v + rng.choice([-1, 1])))
        return repair(cfg)

    def measure(cfgs, phase, bar=-math.inf):
        """Measure once; re-measure candidates scoring above `bar` - 0.3 with
        --repeats runs (median), so a lucky run does not win."""
        rs = run_batch(cfgs, phase, fixed_size=True)
        es = [equal_score(a, r) for r in rs]
        bar = max(bar, best["escore"] if best else -math.inf) - 0.3
        again = [
            c
            for c, r, e in zip(cfgs, rs, es)
            if e is not None
            and e > bar
            and a.repeats > 1
            and r.get("repeats", 1) < a.repeats
        ]
        if again:
            redo = dict(
                zip(
                    map(key, again),
                    run_batch(again, "recheck", fixed_size=True, repeats=a.repeats),
                )
            )
            rs = [redo.get(key(c), r) for c, r in zip(cfgs, rs)]
        return [
            dict(r, escore=equal_score(a, r))
            for r in rs
            if r is not None and equal_score(a, r) is not None
        ]

    def note(r):
        nonlocal best
        if (
            r
            and (not best or r["escore"] > best["escore"])
            and r.get("repeats", 1) >= min(a.repeats, 2)
        ):
            best = r
            s.log(
                f"** best escore {r['escore']:+.3f}: passify {r['t_passify']:.3f}s  "
                f"no-passify {r['t_no_passify']:.3f}s  {describe(r['cfg'])}"
            )

    def fresh():
        cfgs = [s.random_cfg() for _ in range(max(a.jobs * 2, 4))]
        rs = [r for r in run_batch(cfgs, "fresh") if r and r.get("reached")]
        rs = measure([r["cfg"] for r in rs], "fresh") if rs else []
        return max(rs, key=lambda r: r["escore"], default=None)

    def lerp(A, B, t):
        c = interp(A, B, t)
        c["units"] = max(1, round(A["units"] * (B["units"] / A["units"]) ** t))
        return c

    def bisect():
        """Bisection between a passify-wins and a no-passify-wins point; the
        endpoints are drawn with a preference for sizes near --target."""
        pts = [r for r in archive() if rung_signed(r) is not None]
        near = lambda r: (
            -abs(math.log2(max(r["t_passify"], r["t_no_passify"], FLOOR) / a.target))
        )  # noqa: E731
        P = sorted((r for r in pts if rung_signed(r) < 0), key=near, reverse=True)
        N = sorted((r for r in pts if rung_signed(r) > 0), key=near, reverse=True)
        if not P or not N:
            return None
        pick = lambda xs: xs[min(len(xs) - 1, int(rng.expovariate(1 / 5)))]  # noqa: E731
        A, B = dict(pick(P)["cfg"]), dict(pick(N)["cfg"])
        pin = A if rng.random() < 0.5 else B
        A, B = (
            dict(A, **{k: pin[k] for k in PINNED}),
            dict(B, **{k: pin[k] for k in PINNED}),
        )
        ends = measure([A, B], "bisect")
        if len(ends) < 2 or not (rung_signed(ends[0]) or 0) < 0 < (
            rung_signed(ends[1]) or 0
        ):
            s.log(
                "bisect: endpoints no longer on opposite sides after pinning gen_seed/coproc"
            )
            return max(ends, key=lambda r: r["escore"], default=None)
        s.log(f"bisect between\n  A {describe(A)}\n  B {describe(B)}")
        lo, hi, found = 0.0, 1.0, list(ends)
        for _ in range(a.rounds):
            n = max(1, a.jobs)
            ts = [lo + (hi - lo) * i / (n + 1) for i in range(1, n + 1)]
            cfgs = [lerp(A, B, t) for t in ts]
            if (
                len({key(c) for c in cfgs} | {key(lerp(A, B, lo)), key(lerp(A, B, hi))})
                <= 2
            ):
                break  # a single discrete step left
            rs = {key(r["cfg"]): r for r in measure(cfgs, "bisect")}
            found += rs.values()
            seq = (
                [(lo, -1.0)]
                + [(t, rung_signed(rs.get(key(c)))) for t, c in zip(ts, cfgs)]
                + [(hi, 1.0)]
            )
            seq = [(t, v) for t, v in seq if v is not None]
            for (t0, v0), (t1, v1) in zip(seq, seq[1:]):
                if v0 < 0 <= v1:
                    lo, hi = t0, t1
                    break
        return max(found, key=lambda r: r["escore"], default=None)

    def refine(cur):
        sigma, stale = a.sigma, 0
        while stale < a.patience and not out_of_time() and cur["escore"] < -a.good:
            rs = measure(
                [nudge(cur["cfg"], sigma) for _ in range(max(1, a.jobs))],
                "refine",
                cur["escore"],
            )
            b = max(rs, key=lambda r: r["escore"], default=None)
            note(b)
            if b and b["escore"] > cur["escore"]:
                cur, stale, sigma = b, 0, min(0.5, sigma * 1.5)
            else:
                stale += 1
                sigma = max(0.01, sigma * 0.85)
                if b and b["escore"] == cur["escore"]:
                    cur = b  # drift across plateaus
        return cur

    if a.start:
        note(
            max(
                measure([from_args(a.start)], "start"),
                key=lambda r: r["escore"],
                default=None,
            )
        )
    # initial pool of shapes (also the data the first bisections draw from)
    run_batch([s.random_cfg() for _ in range(a.samples)], "random")
    restart = 0
    while not out_of_time():
        kind = ["bisect", "fresh", "bisect", "archive"][restart % 4]
        restart += 1
        if kind == "bisect":
            cur = bisect()
        elif kind == "fresh":
            cur = fresh()
        else:
            pool = sorted(archive(), key=lambda r: -r["escore"])[:10]
            cur = rng.choice(pool) if pool else None
        if cur is None:
            cur = fresh()
        if cur is None:
            continue
        s.log(
            f"\n== restart {restart} ({kind}): escore {cur['escore']:+.2f}  passify "
            f"{cur['t_passify']:.2f}s  no-passify {cur['t_no_passify']:.2f}s  {describe(cur['cfg'])}"
        )
        note(cur)
        refine(cur)
    return sorted(archive(), key=lambda r: -r["escore"])


def sobol(a, s, run_batch):
    """Scrambled Sobol design over every parameter but units; each point is
    grown along the size ladder by evaluate()."""
    try:
        from scipy.stats import qmc
    except ImportError:
        sys.exit(
            "--objective sobol needs scipy: uv run branchsearch.py ... (see branchsearch.py.lock)"
        )
    # gen_seed is not a Sobol dimension: every point gets its own program seed
    keys = [
        k
        for k, (_, v) in s.space.items()
        if k not in ("units", "gen_seed") and len(set(v)) > 1
    ]

    def design(n, sobol_seed, seed_base):
        m = math.ceil(math.log2(max(1, n)))
        pts = qmc.Sobol(len(keys), scramble=True, seed=sobol_seed).random_base2(m)
        cfgs = []
        for i, p in enumerate(pts):
            cfg = {k: v[0] for k, (_, v) in s.space.items()}
            for k, u in zip(keys, p):
                vals = s.space[k][1]
                if k in RATIO_KEYS:
                    lo, hi = min(vals), max(vals)
                    cfg[k] = round(lo + u * (hi - lo), 4)
                else:
                    cfg[k] = vals[min(len(vals) - 1, int(u * len(vals)))]
            cfg["gen_seed"] = seed_base + i
            cfgs.append(repair(cfg))
        return cfgs

    base = a.search_seed * 10**6  # disjoint gen_seeds per --search-seed
    cfgs = design(a.samples, a.search_seed, base)
    s.total = len({s.eval_key(c) for c in cfgs})  # run_batch drops duplicate shapes
    s.t0 = time.monotonic()
    s.log(
        f"sobol: {len(cfgs)} points, {s.total} distinct shapes over {', '.join(keys)}; "
        f"fresh gen_seed per point; ladder {','.join(map(str, a.ladder))}"
    )
    run_batch(cfgs, "sobol")
    if not a.boundary:
        return

    # boundary phase: fixed-size points whose static heuristic_d lies in the band,
    # found without running caesar (separate Sobol sequence and seed range)
    lo, hi = a.boundary_band
    picked, tried = [], 0
    while len(picked) < a.boundary and tried < 64 * a.boundary:
        cand = design(4 * a.boundary, a.search_seed + 10**4 + tried, base + 500_000 + tried)
        tried += len(cand)
        for cfg in cand:
            # the smallest in-band rung that is not predicted trivial: cheapest,
            # and least likely to time out in both modes
            for u in a.ladder:
                c = dict(cfg, units=u)
                st = cfg_stats(c)
                if st["assigns"] > a.max_assigns:
                    break
                trivial = a.skip_trivial and (
                    st["passify_log2"] < a.skip_trivial[0]
                    and st["subst_log2"] < a.skip_trivial[1]
                )
                if lo <= st["heuristic_d"] <= hi and not trivial:
                    picked.append(c)
                    break
            if len(picked) >= a.boundary:
                break
    s.total = None
    s.log(
        f"sobol boundary: {len(picked)} fixed-size points with heuristic_d in "
        f"[{lo:g}, {hi:g}] (from {tried} candidate shapes)"
    )
    by_units = {}
    for c in picked:
        by_units.setdefault(c["units"], []).append(c)
    for u, cs in sorted(by_units.items()):
        run_batch(cs, f"boundary/u{u}", fixed_size=True)


def cfg_stats(cfg):
    """branchgen's statistics for a config, in-process (no caesar, no subprocess)."""
    g = branchgen.Gen(branchgen.parser().parse_args(to_args(cfg)))
    body = g.program()
    return branchgen.stats(body, g.vars)


def main():
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("caesar")
    ap.add_argument(
        "--samples",
        type=int,
        default=40,
        help="random configs to evaluate (default 40)",
    )
    ap.add_argument(
        "--climb",
        type=int,
        default=40,
        help="hill-climbing steps afterwards (default 40)",
    )
    ap.add_argument(
        "--objective",
        choices=["no-passify", "passify", "balanced", "crossover", "equal", "sobol"],
        default="no-passify",
        help="which mode should win; balanced: both slow and about equal (hill climbing); "
        "crossover: bisect between a passify-wins and a no-passify-wins shape; "
        "equal: long search for equal times near --target; "
        "sobol: Sobol-sampled shapes, each grown along the ladder (default: no-passify)",
    )
    ap.add_argument(
        "--end-passify",
        metavar="ARGS",
        help="crossover: branchgen args of a shape where passify wins (default: best of --samples)",
    )
    ap.add_argument(
        "--end-no-passify",
        metavar="ARGS",
        help="crossover: branchgen args of a shape where --no-passify wins (default: best of --samples)",
    )
    ap.add_argument(
        "--rounds", type=int, default=8, help="crossover: bisection rounds (default 8)"
    )
    ap.add_argument(
        "--minutes",
        type=float,
        default=None,
        help="equal: stop after this many minutes (instead of / as well as --climb evaluations)",
    )
    ap.add_argument(
        "--band",
        type=float,
        default=1.5,
        help="equal: no penalty while the slower mode takes --target / band .. --target * band",
    )
    ap.add_argument(
        "--repeats",
        type=int,
        default=3,
        help="equal: runs per mode (median) when re-measuring a candidate for the best; "
        "sobol: runs per mode for results within --noise-band",
    )
    ap.add_argument(
        "--noise-band",
        type=float,
        default=1.25,
        help="sobol: re-measure runs whose modes are less than this factor apart (default 1.25)",
    )
    ap.add_argument(
        "--recheck-timeout",
        type=int,
        default=120,
        help="sobol: timeout for re-running a mode that timed out while the other took "
        ">= --recheck-min seconds (default 120; <= --timeout disables)",
    )
    ap.add_argument(
        "--recheck-min",
        type=float,
        default=5,
        help="sobol: see --recheck-timeout (default 5)",
    )
    ap.add_argument(
        "--skip-trivial",
        type=lambda s: None if s == "none" else tuple(map(float, s.split(","))),
        default=(6.5, 12.0),
        metavar="P,S",
        help="sobol: don't run rungs with passify_log2 < P and subst_log2 < S "
        "(default 6.5,12; none: run every rung)",
    )
    ap.add_argument(
        "--boundary",
        type=int,
        default=0,
        help="sobol: extra fixed-size points with heuristic_d in --boundary-band (default 0)",
    )
    ap.add_argument(
        "--boundary-band",
        type=lambda s: tuple(map(float, s.split(","))),
        default=(8.0, 14.0),
        metavar="LO,HI",
        help="sobol: heuristic_d range for --boundary (default 8,14)",
    )
    ap.add_argument(
        "--patience",
        type=int,
        default=25,
        help="equal: rounds without improvement before restarting elsewhere",
    )
    ap.add_argument(
        "--good",
        type=float,
        default=0.05,
        help="equal: stop refining a point once its score is within this of 0 (about "
        "measurement noise; 0.05 = 3.5%% apart) and look elsewhere",
    )
    ap.add_argument(
        "--sigma",
        type=float,
        default=0.15,
        help="equal: initial step size (fraction of a ratio's range; log-scale for units)",
    )
    ap.add_argument(
        "--cross-units",
        type=int,
        default=None,
        help="crossover: --units for every point on the path (default: from the endpoints' ladders)",
    )
    ap.add_argument(
        "--ladder",
        type=branchrun.ints,
        default=None,
        help=f"balanced/crossover/sobol: --units values tried per shape, smallest first "
        f"(default {','.join(map(str, LADDER))}, ~sqrt(2) steps; sobol: without the 1)",
    )
    ap.add_argument(
        "--target",
        type=float,
        default=None,
        help="balanced/crossover: stop growing a shape once a mode takes this long (default --timeout / 3)",
    )
    ap.add_argument(
        "--timeout", type=int, default=20, help="caesar --timeout per run (default 20)"
    )
    ap.add_argument(
        "--mem",
        type=int,
        default=None,
        help="caesar --mem (MB) per run (caesar's default: 8192). --no-passify typically "
        "fails by exhausting memory, so with --jobs keep jobs x mem below the RAM",
    )
    ap.add_argument(
        "--jobs",
        "-j",
        type=int,
        default=1,
        help="configs evaluated in parallel (default 1). caesar uses one core per run, so "
        "up to the number of *physical* cores minus one; --confirm always runs serially",
    )
    ap.add_argument(
        "--max-assigns",
        type=int,
        default=3000,
        help="skip programs with more assignments than this (default 3000)",
    )
    ap.add_argument(
        "--search-seed", type=int, default=0, help="RNG seed of the search itself"
    )
    ap.add_argument(
        "--start",
        help='branchgen args to start from, e.g. "-u 20 -k 4 -r 1 -d 3 --const-ratio 0.5"',
    )
    ap.add_argument(
        "--space",
        action="append",
        default=[],
        metavar="KEY=V1,V2,...",
        help="override the candidate values of one parameter",
    )
    ap.add_argument(
        "--confirm",
        type=int,
        default=0,
        metavar="K",
        help="re-measure the K best configs with hyperfine across --z3-seeds",
    )
    ap.add_argument("--z3-seeds", type=branchrun.ints, default=[1, 2, 3])
    ap.add_argument(
        "--hyperfine",
        type=int,
        default=5,
        help="hyperfine runs per (mode, z3 seed) for --confirm",
    )
    ap.add_argument(
        "--top", type=int, default=10, help="how many configs to list at the end"
    )
    ap.add_argument("--out", default="branch-search")
    a = ap.parse_args()

    space = dict(SPACE)
    if a.objective == "sobol":
        space.update({k: (SPACE[k][0], v) for k, v in SOBOL_SPACE.items()})
    if a.ladder is None:
        a.ladder = LADDER[1:] if a.objective == "sobol" else LADDER
    for o in a.space:
        k, _, vals = o.partition("=")
        if k not in SPACE:
            sys.exit(f"unknown parameter {k}; known: {', '.join(SPACE)}")
        space[k] = (SPACE[k][0], [parse_value(v) for v in vals.split(",")])
    if a.confirm and not __import__("shutil").which("hyperfine"):
        sys.exit(
            "--confirm needs hyperfine on PATH; try: nix shell nixpkgs#hyperfine -c python3 branchsearch.py ..."
        )

    if a.target is None:
        a.target = a.timeout / 3
    if a.mem:
        branchrun.EXTRA_FLAGS[:] = ["--mem", str(a.mem)]
    s = Search(a, space)
    ex = ThreadPoolExecutor(max_workers=a.jobs)

    def run_batch(cfgs, phase, fixed_size=False, repeats=1):
        """Evaluate configs on the worker pool (deduplicated, configs drawn in
        this thread so the search seed alone decides what gets tried).
        fixed_size: one run per config at its own units (no ladder)."""
        uniq = {}
        for c in cfgs:
            uniq.setdefault(key(c) if fixed_size else s.eval_key(c), c)
        if fixed_size:
            res = dict(
                zip(uniq, ex.map(lambda c: s.run_cfg(c, phase, repeats), uniq.values()))
            )
            return [res[key(c)] for c in cfgs]
        res = dict(zip(uniq, ex.map(lambda c: s.evaluate(c, phase), uniq.values())))
        return [res[s.eval_key(c)] for c in cfgs]

    cross_top = None
    try:
        if a.objective == "crossover":
            cross_top = crossover(a, s, run_batch)
            raise _Done
        if a.objective == "equal":
            cross_top = [dict(r, score=r["escore"]) for r in equal(a, s, run_batch)]
            raise _Done
        if a.objective == "sobol":
            sobol(a, s, run_batch)
            raise _Done
        if a.start:
            run_batch([from_args(a.start)], "start")
        run_batch([s.random_cfg() for _ in range(a.samples)], "random")
        cur, done = s.best(), 0
        while done < a.climb:
            n = min(a.jobs, a.climb - done)
            done += n
            if not cur:
                run_batch([s.random_cfg() for _ in range(n)], "random")
                cur = s.best()
                continue
            # one round: --jobs mutations of the current best in parallel, move
            # to the best of them; >= lets the climb drift across plateaus
            rs = [
                r
                for r in run_batch([s.mutate(cur[0]["cfg"]) for _ in range(n)], "climb")
                if r and not r["excluded"]
            ]
            if rs:
                b = max(rs, key=lambda r: r["score"])
                if b["score"] >= cur[0]["score"]:
                    cur = [b]
    except KeyboardInterrupt:
        print("\ninterrupted, results so far:", file=sys.stderr)
        ex.shutdown(wait=False, cancel_futures=True)
        if a.objective == "equal":
            rs = [dict(r, score=equal_score(a, r)) for r in s.cache.values() if r]
            cross_top = sorted(
                (r for r in rs if r["score"] is not None), key=lambda r: -r["score"]
            )
    except _Done:
        ex.shutdown()
    else:
        ex.shutdown()

    if a.objective == "sobol":  # a dataset, not a ranking: summary only
        with s.lock:
            shapes = [r for r in s.shapes.values() if r]
        known = [r for r in shapes if r.get("signed") is not None]
        print(
            f"\nsobol: {len(s.shapes)} shapes measured, {sum(r['reached'] for r in shapes)} reached "
            f"--target {a.target:g}s; winner known for {len(known)}, passify faster in "
            f"{sum(r['signed'] < 0 for r in known)}"
        )
        print(f"all evaluations (every ladder rung): {s.csv_path}", flush=True)
        return

    top = s.best(a.top)
    if cross_top is not None and a.objective == "equal":
        top = cross_top[: a.top]
        print(
            f"\ntop {len(top)} programs closest to equal runtime around {a.target:g}s (score = "
            f"-(|log2 time ratio| + log2 distance outside the band {a.target / a.band:.2f}"
            f"..{a.target * a.band:.2f}s), 0 = equal; repeats = runs per mode, median):"
        )
        for r in top:
            print(
                f"  {r['score']:+6.3f} x{r.get('repeats', 1)} passify {r['t_passify']:6.3f}s  "
                f"no-passify {r['t_no_passify']:6.3f}s  {describe(r['cfg'])}"
            )
        fams = {}
        for r in cross_top:  # best first, so the first of each family is its best
            fams.setdefault(family(r["cfg"]), r)
        fam = list(fams.values())[: a.top]
        print(
            f"\nbest program of each of the top {len(fam)} families (same integer parameters, "
            f"gen_seed and coproc; only ratios and units differ within one):"
        )
        for r in fam:
            print(
                f"  {r['score']:+6.3f} x{r.get('repeats', 1)} passify {r['t_passify']:6.3f}s  "
                f"no-passify {r['t_no_passify']:6.3f}s  {describe(r['cfg'])}"
            )
        with open(os.path.join(a.out, "equal-top.csv"), "w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(
                [
                    "score",
                    "repeats",
                    "t_passify",
                    "t_no_passify",
                    "family_best",
                    "file",
                    "genargs",
                ]
            )
            best_of = {id(r) for r in fams.values()}
            for r in cross_top[: max(a.top, 200)]:
                w.writerow(
                    [
                        f"{r['score']:.4f}",
                        r.get("repeats", 1),
                        f"{r['t_passify']:.3f}",
                        f"{r['t_no_passify']:.3f}",
                        id(r) in best_of,
                        r["path"],
                        describe(r["cfg"]),
                    ]
                )
    elif cross_top is not None:
        top = cross_top[: a.top]
        print(
            f"\ntop {len(top)} points on the path, closest to equal runtime "
            f"(score = -|log2 time ratio|, 0 = equal; * = a run timed out):"
        )
    elif s.laddered():
        print(
            f"\ntop {len(top)} shapes, at the size where the slower mode first took >= {a.target:g}s "
            f"(score = -|log2 time ratio|, 0 = equal; <= {UNREACHED:g}: target not reached):"
        )
    else:
        winner = "--no-passify" if a.objective == "no-passify" else "passify"
        print(
            f"\ntop {len(top)} configs where {winner} wins most (score = log2 speedup; * = lower bound, a run timed out):"
        )
    for r in top if a.objective != "equal" else []:  # equal printed its own list
        star = (
            " "
            if branchrun.finished(r["v_passify"])
            and branchrun.finished(r["v_no_passify"])
            else "*"
        )
        print(
            f"  {r['score']:+6.2f}{star} passify {r['t_passify']:6.2f}s  no-passify {r['t_no_passify']:6.2f}s"
            f"  {describe(r['cfg'])}"
        )
    print(f"all evaluations: {s.csv_path}", flush=True)

    if a.confirm and top:
        print(
            f"\nconfirming top {min(a.confirm, len(top))} with hyperfine ({a.hyperfine} runs x z3 seeds {a.z3_seeds}):",
            flush=True,
        )
        conf_csv = os.path.join(a.out, "confirm.csv")
        for r in top[: a.confirm]:
            subprocess.run(
                [
                    sys.executable,
                    os.path.join(HERE, "branchrun.py"),
                    a.caesar,
                    "--timeout",
                    str(a.timeout),
                    "--hyperfine",
                    str(a.hyperfine),
                    *(["--mem", str(a.mem)] if a.mem else []),
                    "--z3-seeds",
                    ",".join(map(str, a.z3_seeds)),
                    "--out",
                    a.out,
                    "--csv",
                    conf_csv,
                    "--ratios",
                    str(r["cfg"]["branch_ratio"]),
                    "--depths",
                    str(r["cfg"]["depth"]),
                    "--gen-seeds",
                    str(r["cfg"]["gen_seed"]),
                    "--",
                ]
                # branchrun sets these three itself from --ratios/--depths/--gen-seeds
                + to_args(r["cfg"], skip=("branch_ratio", "depth", "gen_seed")),
                check=False,
            )
        print(f"confirmation results: {conf_csv}")


if __name__ == "__main__":
    main()
