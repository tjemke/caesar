#!/usr/bin/env python3
"""Generate HeyVL encodings of the benchmark programs from Appendix D of

  Batz, Basgöze, Junges, Katoen: "Scalable Probabilistic Program Verification
  via Typed Extended Decision Diagrams", arXiv:2606.15043v1 (DdSolve / TEDDs).

The paper only lists the DdSolve (pGCL dialect) versions of the programs; the
Caesar encodings it compares against are not published (neither in
github.com/dbasgoeze/ddsolve, master or dev, nor in the author's Caesar fork,
which has no commits of its own). These are hand translations following the
paper's description of how Caesar was run (Sec. 12.1) and DdSolve's semantics
(src/ddsolve/wp.py):

  * `@fixpoint`: DdSolve does Kleene iteration from 0 until the result is
    syntactically stable. The paper runs Caesar with the smallest n such that
    Phi^n is the fixpoint. All @fixpoint loops here terminate after at most M
    iterations from the initialised state, so we use `@unroll(M+1, \\infty)`,
    which is then exact. The terminator \\infty (with no calculus annotation)
    makes Caesar classify it as an over-approximation, which is what a coproc
    (upper bound) needs. `@unroll(n, 0)` would be rejected as unsound in a
    coproc by Caesar >= 4.
  * `@unroll(n)` in DdSolve is Phi^n(0) (Phi^n(1) for wlp), an
    under-approximation even for upper-bound queries. Where that loop is not
    bounded (Coupon Collector's inner loop, Refute BRP Cond.), we unroll it by
    hand so the check is exactly DdSolve's. Where it is bounded (Lossy Sum),
    it is exact and we treat it like @fixpoint.
  * `@kinduction(I)` is latticed k-induction (Phi(Psi^{k-1}(I)) <= I with
    Psi(X) = Phi(X) min I) and DdSolve searches for k itself. We use Caesar's
    `@k_induction(k, I)` with the smallest k that Caesar verifies (table K,
    filled by find_k.py).
  * `cwp <= (f, g)` is checked by DdSolve as wp(C, post_1) <= f and
    wlp(C, post_2) >= g separately. We emit two files, `*_wp` (coproc) and
    `*_wlp` (proc). `observe(b)` multiplies by [b] in both calculi, which is
    `assert ?(b)`.
  * `{..}[]{..}` is demonic, i.e. minimum (`if ⊓`), `cost(1)` is `tick 1`, and
    `x ~= uniform(a, b)` samples from [a, b), i.e. `x = unif(a, b-1)`.
  * The untyped dialect has only unsigned integers (UInt, subtraction is
    monus). Uninitialised variables become inputs `init_x`.
  * Strict queries (`wp < ...`, listings 1 and 15) are checked non-strictly.
    Caesar has no strict bound check.

Usage: python3 gen_tedds.py [OUTDIR]   (default: the directory of this script)
"""

import os
import sys
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))

# Parameter values per family. The paper sweeps much larger values (Fig. 9:
# Rabin up to ~25, BRP up to ~60, LShift/Lossy Sum up to ~400), where Caesar
# times out; the exact values are not given. These are chosen around the edge
# of what Caesar 4.2 verifies within ~60s.
PARAMS = {
    "uniform_grid_walk": [2, 3, 4, 5, 6],
    "brp": [2, 4, 6, 8, 10, 12],
    "grid": [2, 3, 4, 6, 8],
    "geo_grid": [2, 3, 4, 5],
    "rabin": [1, 2, 3],
    "coupon_collector": [(2, 2), (3, 2), (3, 3), (4, 3), (4, 4)],
    "lossy_sum": [5, 8, 10, 12],
    "lshift": [5, 10, 20, 40],
    "rshift": [2, 4, 6, 8, 10],
    "multiply": [None],
    "nondet_grow": [2, 4, 8, 16],
    "plane": [5, 10, 20, 50],
    "grid_cond": [2, 3, 4, 6, 8],
    "refute_brp_cond": [3, 5, 10],
    "uniform_grid_walk_cond": [2, 3, 4, 5],
    "nondet_brp": [2, 4, 6, 8, 10, 12],
    "nondet_geo_grid": [2, 3, 4, 5],
    "nondet_grid": [2, 3, 4, 6, 8],
}

# Smallest k for which Caesar's k-induction verifies (find_k.py, Caesar 4.2,
# --no-passify, 60s timeout).
K = {
    "brp": {2: 3, 4: 5, 6: 7, 8: 9, 10: 11, 12: 13},
    "geo_grid": {2: 5, 3: 7, 4: 9},
    "rabin": {1: 6, 2: 10},
    "multiply": {None: 1},
    "nondet_brp": {2: 3, 4: 5, 6: 7, 8: 9},
    "nondet_geo_grid": {2: 5, 3: 7},
}

# Instances where Caesar refuted every k < k0 and timed out on k0: the
# smallest k is >= k0. We use max(k0, PATTERN(bnd)), where the pattern is read
# off the verified instances above (Rabin has none that fits: 4bnd+2 = 14 is
# refuted for bnd = 3).
K_TIMEOUT = {
    "geo_grid": {5: 11},
    "rabin": {3: 15},
    "nondet_brp": {10: 10, 12: 10},
    "nondet_geo_grid": {4: 8, 5: 8},
}
PATTERN = {
    "brp": lambda b: b + 1,
    "nondet_brp": lambda b: b + 1,
    "geo_grid": lambda b: 2 * b + 1,
    "nondet_geo_grid": lambda b: 2 * b + 1,
}


def k_for(family, bnd):
    k = K.get(family, {}).get(bnd)
    if k is not None:
        return k
    k0 = K_TIMEOUT.get(family, {}).get(bnd)
    if k0 is not None:
        return max(k0, PATTERN.get(family, lambda b: 0)(bnd))
    return 1


def k_note(family, bnd):
    k = k_for(family, bnd)
    if K.get(family, {}).get(bnd) is not None:
        return f"k = {k} (smallest k Caesar verifies)."
    k0 = K_TIMEOUT.get(family, {}).get(bnd)
    if k0 is not None:
        how = "the pattern of the smaller instances" if k > k0 else "that lower bound"
        return (f"k = {k}: Caesar refutes all k < {k0} and times out on k = {k0} "
                f"(60s, find_k.py); k is taken from {how}. Not verified.")
    return f"k = {k} (not searched)."


def frac(q):
    q = Fraction(q)
    return str(q.numerator) if q.denominator == 1 else f"{q.numerator}/{q.denominator}"


def indent(text, n=1):
    pad = "    " * n
    return "\n".join(pad + l if l.strip() else l for l in text.strip("\n").split("\n"))


def header(listing, title, src, notes=()):
    lines = [
        f"// TEDD benchmark (arXiv:2606.15043v1, Appendix D, Listing {listing}: {title})",
        "// Generated by gen_tedds.py; do not edit by hand.",
        "//",
        "// DdSolve original:",
    ]
    lines += ["//   " + l for l in src.strip("\n").split("\n")]
    if notes:
        lines.append("//")
        lines += ["// " + n for n in notes]
    return "\n".join(lines) + "\n\n"


def proc(kind, name, params, rets, pre, post, body, calculus=None):
    ann = f"@{calculus} " if calculus else ""
    return (
        f"{ann}{kind} {name}({params}) -> ({rets})\n"
        f"    pre {pre}\n"
        f"    post {post}\n"
        "{\n" + indent(body) + "\n}\n"
    )


def unroll_manually(guard, body, n, base):
    """Phi^n(base) for `while guard { body }` as nested ifs, n >= 1.

    `base` is the statement standing for the terminator; it is only reached
    when the guard still holds after n-1 iterations.
    """
    inner = base
    for _ in range(n):
        inner = f"if {guard} {{\n{indent(body)}\n{indent(inner)}\n}} else {{}}"
    return inner


INF = "\\infty"

# --------------------------------------------------------------------------
# D.1 piecewise linear programs


def uniform_grid_walk(B, cond=None):
    # k grows every iteration: at most B iterations.
    obs = ""
    if cond:
        obs = (
            "\nvar o: Bool = flip(1/2)\n"
            f"if o {{ assert ?(a < {B}) }} else {{ assert ?(b < {B}) }}"
        )
    term = "0" if cond == "wlp" else INF
    body = (
        "a = 0\nb = 0\nk = 0\n"
        f"@unroll({B + 1}, {term})\n"
        f"while (a < {B}) && (b < {B}) && (k < {B}) {{\n"
        "    var c: Bool = flip(1/2)\n"
        f"    if c {{ a = unif(0, {B}) }} else {{ b = unif(0, {B}) }}\n"
        "    k = k + 1" + ("\n" + indent(obs) if obs else "") + "\n}"
    )
    rets = "a: UInt, b: UInt, k: UInt"
    if cond is None:
        src = f"""\
wp < bnd                                    (bnd = {B})
a:=0; b:=0; k:=0;
@fixpoint
while (a < bnd & b < bnd & k < bnd) {{
  {{ a ~= uniform(0, bnd+1); }} [1/2] {{ b ~= uniform(0, bnd+1); }};
  k := k+1;
}}
// a"""
        name = f"uniform_grid_walk_{B}"
        return (
            name,
            header(1, "UniformGridWalk", src, ["Strict '<' of the original is checked as '<='."])
            + proc("coproc", name, "", rets, str(B), "a", body),
            False,
        )
    src = f"""\
cwp < (bnd, 1/2)                            (bnd = {B})
a:=0; b:=0; k:=0;
@fixpoint
while (a < bnd & b < bnd & k < bnd) {{
  {{ a ~= uniform(0, bnd+1); }} [1/2] {{ b ~= uniform(0, bnd+1); }};
  k := k + 1;
  {{ observe(a < bnd) }} [1/2] {{ observe(b < bnd) }}
}}
// (a, 1)"""
    name = f"uniform_grid_walk_cond_{cond}_{B}"
    if cond == "wp":
        h = header(15, "UniformGridWalk Cond.", src,
                   ["wp part: wp(C, a) <= bnd (strict '<' checked as '<=')."])
        return name, h + proc("coproc", name, "", rets, str(B), "a", body), False
    h = header(15, "UniformGridWalk Cond.", src,
               ["wlp part: wlp(C, 1) >= 1/2 (strict '>' checked as '>=')."])
    return name, h + proc("proc", name, "", rets, "1/2", "1", body), False


BRP_SRC = """\
wp <= ite(toSend <= bnd, totalFailed + 10, infty)     (bnd = {B})
@kinduction(ite(toSend <= bnd, totalFailed + 10, infty))
while (failed < maxFailed & sent < toSend) {{
{choice}
}}
// totalFailed"""

BRP_VARS = ["toSend", "sent", "maxFailed", "failed", "totalFailed"]


def _brp_flip(p):
    return (
        f"var c: Bool = flip({p})\n"
        "if c {\n    failed = 0\n    sent = sent + 1\n"
        "} else {\n    failed = failed + 1\n    totalFailed = totalFailed + 1\n}"
    )


def _brp(B, nondet):
    fam = "nondet_brp" if nondet else "brp"
    k = k_for(fam, B)
    params = ", ".join(f"init_{v}: UInt" for v in BRP_VARS)
    rets = ", ".join(f"{v}: UInt" for v in BRP_VARS)
    init = "\n".join(f"{v} = init_{v}" for v in BRP_VARS)
    if nondet:
        choice = f"if ⊓ {{\n{indent(_brp_flip('9/10'))}\n}} else {{\n{indent(_brp_flip('91/100'))}\n}}"
        src_choice = (
            "  { { failed:=0; sent:=sent+1; } [9/10] { failed:=failed+1; totalFailed:=totalFailed+1 } }\n"
            "  [] { { failed:=0; sent:=sent+1; } [91/100] { failed:=failed+1; totalFailed:=totalFailed+1; } }"
        )
    else:
        choice = _brp_flip("9/10")
        src_choice = "  { failed:=0; sent:=sent+1; } [9/10] { failed:=failed+1; totalFailed:=totalFailed+1; }"
    inv = f"ite(toSend <= {B}, totalFailed + 10, {INF})"
    pre = f"ite(init_toSend <= {B}, init_totalFailed + 10, {INF})"
    body = (
        f"{init}\n@k_induction({k}, {inv})\n"
        "while (failed < maxFailed) && (sent < toSend) {\n" + indent(choice) + "\n}"
    )
    name = f"{fam}_{B}"
    h = header(16 if nondet else 2, "Non. Det. BRP" if nondet else "BRP",
               BRP_SRC.format(B=B, choice=src_choice), [k_note(fam, B)])
    return name, h + proc("coproc", name, params, rets, pre, "totalFailed", body, "wp"), False


def brp(B):
    return _brp(B, False)


def nondet_brp(B):
    return _brp(B, True)


def _grid(B, variant):
    # at most 2B-1 iterations from a = b = 0
    n = 2 * B
    rets = "a: UInt, b: UInt"
    if variant == "nondet":
        step = "if ⊓ { a = a + 1 } else { b = b + 1 }\ntick 1"
    else:
        step = "var c: Bool = flip(1/2)\nif c { a = a + 1 } else { b = b + 1 }"
        if variant in ("cond_wp", "cond_wlp"):
            step += "\nassert ?(a <= b)"
    term = "0" if variant == "cond_wlp" else INF
    body = (
        f"a = 0\nb = 0\n@unroll({n}, {term})\n"
        f"while (a < {B}) && (b < {B}) {{\n" + indent(step) + "\n}"
    )
    if variant == "plain":
        src = f"""\
wp <= bnd                                   (bnd = {B})
a:=0; b:=0;
@fixpoint
while (a < bnd & b < bnd) {{
  {{ a:=a+1; }} [1/2] {{ b:=b+1; }}
}}
// a"""
        name = f"grid_{B}"
        return name, header(3, "Grid", src) + proc("coproc", name, "", rets, str(B), "a", body), False
    if variant == "nondet":
        src = f"""\
wp <= bnd + bnd - 2                         (bnd = {B})
a:=0; b:=0;
@fixpoint
while (a < bnd & b < bnd) {{
  {{ a:=a+1 }} [] {{ b:=b+1 }}
  cost(1);
}}
// 0"""
        name = f"nondet_grid_{B}"
        return name, header(18, "Non. Det. Grid", src) + proc(
            "coproc", name, "", rets, f"({B} + {B}) - 2", "0", body), False
    src = f"""\
cwp <= (bnd/2, 1/bnd)                       (bnd = {B})
a:=0; b:=0;
@fixpoint
while (a < bnd & b < bnd) {{
  {{ a:=a+1; }} [1/2] {{ b:=b+1; }}
  observe(a <= b);
}}
// (a, 1)"""
    if variant == "cond_wp":
        name = f"grid_cond_wp_{B}"
        return name, header(13, "Grid Cond.", src, ["wp part: wp(C, a) <= bnd/2."]) + proc(
            "coproc", name, "", rets, frac(Fraction(B, 2)), "a", body), False
    name = f"grid_cond_wlp_{B}"
    text = header(13, "Grid Cond.", src, ["wlp part: wlp(C, 1) >= 1/bnd."]) + proc(
        "proc", name, "", rets, frac(Fraction(1, B)), "1", body)
    if B < 4:
        # e.g. bnd = 2: wlp(C, 1) = 1/2 * (1/2 * 1/2 + 1/2 * 1) = 3/8 < 1/2
        return name, ("// XFAIL: the paper's bound wlp(C, 1) >= 1/bnd does not hold "
                      "for bnd < 4 (bnd = 2: wlp = 3/8)\n" + text), True
    return name, text, False


def grid(B):
    return _grid(B, "plain")


def nondet_grid(B):
    return _grid(B, "nondet")


def grid_cond_wp(B):
    return _grid(B, "cond_wp")


def grid_cond_wlp(B):
    return _grid(B, "cond_wlp")


def _geo_grid(B, nondet):
    fam = "nondet_geo_grid" if nondet else "geo_grid"
    k = k_for(fam, B)
    if nondet:
        step = (
            "if ⊓ {\n    var c: Bool = flip(1/2)\n    if c { a = a + 1 } else { b = b + 1 }\n"
            "} else {\n    a = a + 1\n}"
        )
        src_step = "{ { a:=a+1; } [1/2] { b:=b+1 } } [] { a:=a+1; }"
    else:
        step = "var c: Bool = flip(1/2)\nif c { a = a + 1 } else { b = b + 1 }"
        src_step = "{ a:=a+1; } [1/2] { b:=b+1; }"
    step += (
        "\nvar s: Bool = flip(1/2)\n"
        f"if s {{}} else {{\n    if !((a < {B}) && (b < {B})) {{ run = 0 }} else {{}}\n}}"
    )
    body = (
        f"run = 1\na = 0\nb = 0\n@k_induction({k}, a + {B})\n"
        "while run > 0 {\n" + indent(step) + "\n}"
    )
    src = f"""\
wp <= bnd                                   (bnd = {B})
run:=1; a:=0; b:=0;
@kinduction(a+bnd)
while (run > 0) {{
  {src_step}
  {{}} [1/2] {{ if (!(a < bnd & b < bnd)) {{ run:=0; }} else {{ skip; }} }}
}}
// a"""
    name = f"{fam}_{B}"
    h = header(17 if nondet else 4, "Non. Det. GeoGrid" if nondet else "GeoGrid", src,
               [k_note(fam, B)])
    return name, h + proc("coproc", name, "", "run: UInt, a: UInt, b: UInt", str(B), "a", body, "wp"), False


def geo_grid(B):
    return _geo_grid(B, False)


def nondet_geo_grid(B):
    return _geo_grid(B, True)


def rabin(B):
    k = k_for("rabin", B)
    bound = f"5/7 + {frac(Fraction(1, 10 ** B))}"
    vs = ["i", "n", "d", "phase"]
    params = ", ".join(f"init_{v}: UInt" for v in vs)
    rets = ", ".join(f"{v}: UInt" for v in vs)
    init = "\n".join(f"{v} = init_{v}" for v in vs)
    inv = f"ite(((1 < i) && (i < 4)) && (phase == 0), {bound}, 1)"
    pre = f"ite(((1 < init_i) && (init_i < 4)) && (init_phase == 0), {bound}, 1)"
    body = (
        f"{init}\n@k_induction({k}, {inv})\n"
        "while (1 < i) || (phase == 1) {\n"
        "    if phase == 0 {\n        n = i\n        phase = 1\n    } else {\n"
        "        if 0 < n {\n            var c: Bool = flip(1/2)\n"
        "            if c { d = 0 } else { d = 1 }\n"
        "            i = i - d\n            n = n - 1\n"
        "        } else {\n            phase = 0\n        }\n    }\n}"
    )
    src = f"""\
wp <= ite(1<i & i<4 & phase == 0, (5/7)+(1/10^bnd), 1)    (bnd = {B})
@kinduction(ite(1<i & i<4 & phase == 0, (5/7)+(1/10^bnd), 1))
while (1<i | phase == 1) {{
  if (phase == 0) {{ n:=i; phase:=1; }}
  else {{ if (0<n) {{ {{d:=0;}} [1/2] {{d:=1;}} i:=i-d; n:=n-1; }} else {{ phase:=0; }} }}
}}
// ite(i == 1, 1, 0)"""
    name = f"rabin_{B}"
    h = header(5, "Rabin", src, [k_note("rabin", B)])
    return name, h + proc("coproc", name, params, rets, pre, "[i == 1]", body, "wp"), False


# --------------------------------------------------------------------------
# D.2 array programs (typed dialect; int[] is []Int, uint is UInt)


def coupon_collector(BU):
    B, U = BU
    inits = "\n".join(f"a = store(a, {j}, 0)" for j in range(B + 1))
    inner = unroll_manually(
        "select(a, i) != 0", f"i = unif(0, {B - 1})\ntick 1", U, "assert ?(false)"
    )
    body = (
        f"a = init_a\n{inits}\ni = 0\nz = 0\n"
        f"@unroll({B + 1}, {INF})\n"
        f"while z < {B} {{\n"
        f"    // @unroll({U}) while (a[i] != 0) {{ i ~= uniform(0, {B}); cost(1); }}, i.e. Phi^{U}(0)\n"
        + indent(inner) + "\n"
        "    a = store(a, i, 1)\n    z = z + 1\n}"
    )
    src = f"""\
wp <= (bnd * bnd) * (1/2)                   (bnd = {B}, unrbnd = {U})
int[] a; uint k; uint z; uint i;
a[0]:=0; ... ; a[bnd]:=0;
i:=0; z:=0;
@fixpoint
while (z < bnd) {{
  @unroll(unrbnd)
  while (a[i] != 0) {{ i ~= uniform(0, bnd); cost(1); }}
  a[i]:=1; z:=z+1;
}}
// 0"""
    name = f"coupon_collector_{B}_u{U}"
    h = header(6, "Coupon Collector", src, [
        "The inner @unroll(unrbnd) is DdSolve's Phi^unrbnd(0), an under-approximation;",
        "it is unrolled by hand (Caesar >= 4 rejects @unroll(k, 0) in a coproc).",
        "The unused variable k is dropped. unrbnd values are not given in the paper.",
    ])
    return name, h + proc("coproc", name, "init_a: []Int", "a: []Int, z: UInt, i: UInt",
                          frac(Fraction(B * B, 2)), "0", body), False


def lossy_sum(B):
    s = " + ".join(f"select(init_A, {j})" for j in range(B))
    # Caesar 4.2 does not constrain the elements of a []UInt to be >= 0
    # (spurious counter-examples with negative elements), so the pre states
    # it explicitly for the elements that are read.
    nonneg = " && ".join(f"(select(init_A, {j}) >= 0)" for j in range(B))
    body = (
        "x = 0\nj = 0\n"
        f"@unroll({B + 1}, {INF})\n"
        f"while j < {B} {{\n"
        "    var c: Bool = flip(1/2)\n"
        "    if c { x = x + select(init_A, j) } else {}\n"
        "    j = j + 1\n}"
    )
    src = f"""\
wp <= 1/2 * (A[0] + ... + A[bnd-1])         (bnd = {B})
int[] A; uint j; uint x;
x:=0; j:=0;
@unroll(bnd+1)
while (j < bnd) {{
  {{ x:=x+A[j]; }} [1/2] {{ }}
  j:=j+1;
}}
// x"""
    name = f"lossy_sum_{B}"
    h = header(7, "Lossy Sum", src, [
        "A is []UInt instead of int[] so that the post x is a valid expectation.",
        "The pre is guarded by A[j] >= 0 because Caesar 4.2 leaves []UInt elements",
        "unconstrained (otherwise: spurious counter-example with negative elements).",
        "The loop runs exactly bnd times, so @unroll(bnd+1) is exact.",
    ])
    return name, h + proc("coproc", name, "init_A: []UInt", "x: UInt, j: UInt",
                          f"ite({nonneg}, (1/2) * ({s}), {INF})", "x", body), False


def _shift(B, left):
    def sel(arr, j):
        return f"select({arr}, {j})"

    if left:
        upd = "a = store(a, i, select(a, i + 1))"
        pre = (f"ite({sel('init_a', 0)} == {sel('init_a', B)}, "
               f"ite({sel('init_a', 1)} == {sel('init_a', B)}, 1, 1/2), "
               f"ite({sel('init_a', 1)} == {sel('init_a', B)}, 1/2, 0))")
        src_upd = "{ a[i]:=a[i+1]; } [1/2] { }"
        src_pre = "ite(a[0] == a[bnd], ite(a[1] == a[bnd], 1, 1/2), ite(a[1] == a[bnd], 1/2, 0))"
    else:
        upd = "a = store(a, i + 1, select(a, i))"
        pre = f"ite({sel('init_a', 0)} == {sel('init_a', B)}, 1, 1/2)"
        src_upd = "{ a[i+1]:=a[i]; } [1/2] { }"
        src_pre = "ite(a[0] == a[bnd], 1, 1/2)"
    body = (
        "a = init_a\ni = 0\n"
        f"@unroll({B + 1}, {INF})\n"
        f"while i < {B} {{\n"
        "    var c: Bool = flip(1/2)\n"
        f"    if c {{ {upd} }} else {{}}\n"
        "    i = i + 1\n}"
    )
    src = f"""\
wp <= {src_pre}    (bnd = {B})
int[] a; uint i;
i:=0;
@fixpoint
while (i < bnd) {{
  {src_upd}
  i:=i+1;
}}
// ite(a[0] == a[bnd], 1, 0)"""
    fam = "lshift" if left else "rshift"
    name = f"{fam}_{B}"
    h = header(8 if left else 9, "LShift" if left else "RShift", src)
    return name, h + proc("coproc", name, "init_a: []Int", "a: []Int, i: UInt", pre,
                          f"[select(a, 0) == select(a, {B})]", body), False


def lshift(B):
    return _shift(B, True)


def rshift(B):
    return _shift(B, False)


# --------------------------------------------------------------------------
# D.3 non-linear programs


def multiply(_):
    k = k_for("multiply", None)
    body = (
        "r = 0\ni = 0\n"
        f"@k_induction({k}, ite(i < init_m, r + ((init_m - i) * init_n), r))\n"
        "while i < init_m {\n    r = r + init_n\n    i = i + 1\n}"
    )
    src = """\
wp <= m * n
uint r; uint i; uint n; uint m;
r:=0; i:=0;
@kinduction(ite(i < m, r + (m-i)*n, r))
while (i < m) { r:=r+n; i:=i+1; }
// r"""
    h = header(10, "Multiply", src, [k_note("multiply", None)])
    return "multiply", h + proc("coproc", "multiply", "init_n: UInt, init_m: UInt",
                                "r: UInt, i: UInt", "init_m * init_n", "r", body, "wp"), False


def nondet_grow(B):
    body = (
        "a = init_a\nr = init_r\ni = 0\n"
        f"@unroll({B + 1}, {INF})\n"
        f"while i < {B} {{\n"
        "    if ⊓ { a = a + 1 } else { a = a * a }\n"
        "    i = i + 1\n}\n"
        "if r > a { r = r - a } else {}"
    )
    src = f"""\
wp <= r                                     (bnd = {B})
uint i; uint a; uint r;
i:=0;
@fixpoint
while (i < bnd) {{
  {{ a:=a+1; }} [] {{ a:=a*a; }}
  i:=i+1;
}}
if (r > a) {{ r:=r-a; }} else {{ skip; }}
// r"""
    name = f"nondet_grow_{B}"
    return name, header(11, "Non. Det. Grow", src) + proc(
        "coproc", name, "init_a: UInt, init_r: UInt", "a: UInt, r: UInt, i: UInt",
        "init_r", "r", body), False


def plane(B):
    # i runs from 1 to B-2: B-2 iterations
    body = (
        f"var c: Bool = flip(1/{B})\n"
        "if c { everybody_own_seat = 1 } else { everybody_own_seat = 0 }\n"
        "i = 1\n"
        f"@unroll({B - 1}, {INF})\n"
        f"while i < {B - 1} {{\n"
        "    if everybody_own_seat == 0 {\n"
        f"        var s: Bool = flip((1 / ({B} - i)) * (1 / ({B} - i)))\n"
        "        if s { everybody_own_seat = 1 } else {}\n"
        "    } else {}\n"
        "    i = i + 1\n}"
    )
    src = f"""\
wp <= 1/2                                   (bnd = {B})
uint everybody_own_seat; uint i;
{{ everybody_own_seat:=1; }} [1/bnd] {{ everybody_own_seat:=0; }}
i:=1;
@fixpoint
while (i < bnd - 1) {{
  if (everybody_own_seat == 0) {{
    {{ everybody_own_seat:=1; }} [(1/(bnd-i))*(1/(bnd-i))] {{ }}
  }} else {{ skip; }}
  i:=i+1;
}}
// everybody_own_seat"""
    name = f"plane_{B}"
    return name, header(12, "Plane", src) + proc(
        "coproc", name, "", "everybody_own_seat: UInt, i: UInt", "1/2", "everybody_own_seat", body), False


# --------------------------------------------------------------------------
# D.4 conditioned programs (Grid Cond. and UGW Cond. above)


def refute_brp_cond_wlp(B):
    params = ", ".join(f"init_{v}: UInt" for v in BRP_VARS)
    rets = ", ".join(f"{v}: UInt" for v in BRP_VARS)
    init = "\n".join(f"{v} = init_{v}" for v in BRP_VARS)
    step = _brp_flip("9/10") + "\nassert ?(failed < 0)"
    loop = unroll_manually("(failed < maxFailed) && (sent < toSend)", step, B, "// terminator 1 (= post)")
    src = f"""\
cwp <= (infty, 1/2)                         (bnd = {B})
@unroll(bnd)
while (failed < maxFailed & sent < toSend) {{
  {{ failed:=0; sent:=sent+1 }} [9/10] {{ failed:=failed+1; totalFailed:=totalFailed+1 }}
  observe(failed < 0);
}}
// (totalFailed, 1)"""
    name = f"refute_brp_cond_wlp_{B}"
    h = header(14, "Refute BRP Cond.", src, [
        "wlp part only: wlp(C, 1) >= 1/2 with DdSolve's Phi^bnd(1), unrolled by hand.",
        "The wp part (wp <= infty) is trivially true and omitted.",
        "Expected to fail: observe(failed < 0) never holds for unsigned failed.",
    ])
    text = "// XFAIL: refutation benchmark, wlp(C, 1) >= 1/2 does not hold\n" + h + proc(
        "proc", name, params, rets, "1/2", "1", init + "\n" + loop)
    return name, text, True


# --------------------------------------------------------------------------

FAMILIES = {
    "uniform_grid_walk": [uniform_grid_walk],
    "brp": [brp],
    "grid": [grid],
    "geo_grid": [geo_grid],
    "rabin": [rabin],
    "coupon_collector": [coupon_collector],
    "lossy_sum": [lossy_sum],
    "lshift": [lshift],
    "rshift": [rshift],
    "multiply": [multiply],
    "nondet_grow": [nondet_grow],
    "plane": [plane],
    "grid_cond": [grid_cond_wp, grid_cond_wlp],
    "refute_brp_cond": [refute_brp_cond_wlp],
    "uniform_grid_walk_cond": [lambda B: uniform_grid_walk(B, "wp"),
                               lambda B: uniform_grid_walk(B, "wlp")],
    "nondet_brp": [nondet_brp],
    "nondet_geo_grid": [nondet_geo_grid],
    "nondet_grid": [nondet_grid],
}


def instances(family, param):
    for gen in FAMILIES[family]:
        yield gen(param)


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else HERE
    os.makedirs(out, exist_ok=True)
    count = 0
    for family, params in PARAMS.items():
        for p in params:
            for name, text, _xfail in instances(family, p):
                with open(os.path.join(out, name + ".heyvl"), "w", encoding="utf-8") as f:
                    f.write(text)
                count += 1
    print(f"wrote {count} files to {out}")


if __name__ == "__main__":
    main()
