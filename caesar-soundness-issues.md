# Caesar soundness issues

Run with `caesar verify <file>`. All results were reproduced on two builds:
- upstream `main` (`moves-rwth/caesar` @ `5d45c6428`): default features, bundled statically
  linked Z3 4.15.1
- branch `feat/passification-4.2` @ `bd67ad322`: system Z3 5.4.1 from nix

The two builds agree on everything except 1e, where the difference comes from the branch's
encoding, not the Z3 version (see there).

## Issue 1: values of unsigned types that the solver may make negative

Some `UInt`/`UReal`/`EUReal` values are not known to satisfy their type's constraint
(≥ 0, or real part ≥ 0 for `EUReal`; also inner list `len` ≥ 0):
- list elements (1a–1d)
- results of division / modulo by zero (1e)

The SMT solver may therefore pick impossible negative values. This only adds models, so
proofs stay sound: it cannot make a false property verify. But it gives **spurious
counter-examples**, i.e. unsound refutations, and proofs of true properties can fail.

Cause for lists (1a–1d):
- `z3rro/src/list.rs:267`: `List::smt_invariant` only constrains `len`.
- `src/smt/mod.rs:243`: `ty_to_sort` encodes `UInt`/`UReal` elements as plain `Int`/`Real`.
- `src/smt/symbolic.rs:44` (`Symbolic::from_dynamic`), used by `select` (`src/intrinsic/list.rs:81`),
  wraps values with `UInt::unchecked_from_int` / `UReal::unchecked_from_real`; for `EUReal`,
  `z3rro/src/eureal/datatype.rs:154` (`get_ureal`) does the same.

### 1a. `[]UInt`: counter-example `xs: [(- 1)]`

```
proc list_neg(xs: []UInt) -> ()
    pre ?(len(xs) > 0)
    post ?(true)
{
    var x: UInt = select(xs, 0)
    var y: Int = x
    assert ?(y >= 0)
}
```

### 1b. `[]UReal`: counter-example `xs: [(- 1.0)]`

```
proc list_ureal(xs: []UReal) -> ()
    pre ?(len(xs) > 0)
    post ?(true)
{
    var x: UReal = select(xs, 0)
    var y: Real = x
    assert ?(y >= 0)
}
```

### 1c. `[]EUReal`: counter-example `xs: [(Rplus_real (- 1.0))]`

`assert ?(x >= 0)` happens to verify (likely simplified away); this does not:

```
proc list_eureal_add(xs: []EUReal) -> ()
    pre ?(len(xs) > 0)
    post ?(true)
{
    var x: EUReal = select(xs, 0)
    assert ?(x + 1 >= 1)
}
```

The same assertion on a plain `x: EUReal` parameter verifies.

### 1d. Other ways to reach the same bug

Each of these gives a counter-example with a negative value.

Nested list: the inner list's **length** is `-1`.

```
proc nested_list_len(xss: [][]UInt) -> ()
    pre ?(len(xss) > 0)
    post ?(true)
{
    var inner: []UInt = select(xss, 0)
    var l: UInt = len(inner)
    var i: Int = l
    assert ?(i >= 0)
}
```

List returned by a procedure call: `xs: [(- 1)]`.

```
proc get() -> (xs: []UInt)
    pre ?(true)
    post ?(len(xs) > 0)

proc proc_out_list() -> ()
    pre ?(true)
    post ?(true)
{
    var xs: []UInt = get()
    var x: UInt = select(xs, 0)
    var i: Int = x
    assert ?(i >= 0)
}
```

List returned by a domain function: `mk: [(- 1)]`.

```
domain D {
    func mk() : []UInt
}

proc func_list_return() -> ()
    pre ?(len(mk()) > 0)
    post ?(true)
{
    var x: UInt = select(mk(), 0)
    var i: Int = x
    assert ?(i >= 0)
}
```

List bound by a quantifier:

```
proc quant_list(z: Int) -> ()
    pre ?(z == 0)
    post ?(true)
{
    assert ?(forall xs: []UInt. ((len(xs) > 0) ==> (select(xs, 0) >= z)))
}
```

Checked and **not** affected (all verify): a plain `UInt` quantifier, a `UInt`/`UReal`/`EUReal`
returned by a domain function, reading back a `store`d value.

### 1e. Division / modulo by zero on unsigned types

`/` and `%` are passed straight to SMT (`src/smt/translate_exprs.rs`, `t_ureal` / `t_uint`;
`z3rro/src/ureal.rs` `Div`, `z3rro/src/uint.rs` `modulo`). Z3 leaves `x / 0` and `x mod 0`
unspecified, so the result of an unsigned operation can be negative. Z3 4.15.1 picks
`/0 = -1.0`.

`website/docs/heyvl/expressions.md:130` documents that division by zero is *arbitrary*, but
not that an unsigned result may be negative.

**Already known upstream:** moves-rwth/caesar#86, "Handle division by zero for non-negative
types" (open, `bug`). It notes this can also break error reporting: slicing removed *all*
assertions from a counter-example.

No upstream issue covers the list cases 1a–1d.

Both builds give a counter-example (`x: 7719, d: 0`):

```
proc ureal_div_zero_inline(x: UReal, d: UReal) -> ()
    pre ?(d == 0)
    post ?(true)
{
    var r: Real = x / d
    assert ?(r >= 0)
}

proc uint_mod_zero_inline(x: UInt, d: UInt) -> ()
    pre ?(d == 0)
    post ?(true)
{
    var i: Int = x % d
    assert ?(i >= 0)
}
```

Builds differ: if the result is first stored in an unsigned variable
(`var q: UReal = x / d; var r: Real = q`, or the same with `%` and `UInt`), upstream `main`
gives a counter-example but the passification branch verifies. The passified query declares
`q` as a fresh constant with the asserted constraint `q ≥ 0`, which forces `x/0 ≥ 0`. The
branch's query is `unsat` and upstream's is `sat` on *both* Z3 4.15.1 and 5.4.1, so this is an
encoding difference, not a solver-version one.

## Issue 2: `@unroll` / `@omega_invariant` soundness ignores an explicit terminator

With a calculus annotation, the soundness checker decides under/over-approximation from the
calculus alone and never looks at the explicit terminator:
- `src/proof_rules/mod.rs:78` (`infer_fixpoint_kind`)
- `src/proof_rules/unroll.rs:89` (`get_approximation`); the same pattern is in
  `src/proof_rules/omega.rs:116` (confirmed by 2c).

The encoding does use the explicit terminator (`select_terminator`), so the soundness verdict
and the error label (`vc[S] ≤ wp[S]`) can be wrong.

### 2a. Sound proof rejected: `@wp coproc` with `\infty`

Reported as "Unsound verification … wp is under-approximated", but Φᵏ(∞) ≥ lfp, so it is sound.

```
@wp
coproc unroll_inf(x: UInt) -> (y: UInt)
    pre 1
    post [y == 0]
{
    y = x
    @unroll(3, \infty)
    while 0 < y { y = 0 }
}
```

Without `@wp` it verifies under the inferred `uwlp` semantics, which is a sound workaround for
`wp` upper bounds since gfp ≥ lfp.

### 2b. Unsound proof accepted: `@wp proc` with `\infty`

The loop never terminates, so `wp = 0`, yet Caesar reports **Verified**. The only diagnostic is
a `terminator-mismatch` warning.

```
@wp
proc unroll_inf_proc() -> ()
    pre 1
    post 1
{
    var b: Bool = true
    @unroll(3, \infty)
    while b { b = true }
}
```

### 2c. Same for `@omega_invariant`

Unsound proof accepted: **Verified**, with only the `terminator-mismatch` warning. With the
matching terminator `0` the same program correctly gives a counter-example.

```
@wp
proc omega_inf_proc() -> ()
    pre 1
    post 1
{
    var b: Bool = true
    @omega_invariant(n, 1, \infty)
    while b { b = true }
}
```

Sound proof rejected ("Unsound verification … under-approximation conflicts with coproc
direction"):

```
@wp
coproc omega_inf_coproc(x: UInt) -> (y: UInt)
    pre 1
    post [y == 0]
{
    y = x
    @omega_invariant(n, 1, \infty)
    while 0 < y { y = 0 }
}
```

`@omega_invariant` only gained a terminator argument in #126, so for this rule the bug dates
from there.

### Is the warning intentional?

- Keeping the mismatch a **warning** is deliberate: `website/docs/proof-rules/unrolling.md:49-50`
  says "An explicit terminator is always used. Caesar warns if it does not match"
  (commit `908e4bd59`). The tests in `7dacfeba2` assert `ReportKind::Warning`, fatal only
  with `--werr`.
- The soundness checker trusting a mismatched terminator does **not** look intended:
  - `website/docs/proof-rules/approximations.md:57` promises diagnostics for unsound
    "proof-rule/calculus setup", and terminators are not in the "Not checked" list.
  - `test_optional_terminator_inference_soundness` (`src/proof_rules/calculus/tests.rs`)
    never combines a calculus annotation with a mismatched terminator.
  - `verify_test` runs with `--werr` (`src/driver/commands/verify.rs:104-112`), so such a
    case would fail before the soundness checker runs.
  - The bug predates #126. 2b verifies with no warning at all on `27ae860e` (just before
    #126), v4.0.2 and v3.0.0. 2a gives "Unsound verification" on `27ae860e` and v4.0.2. v3.0.0
    rejects it outright: `@unroll` in `@wp` was only allowed in procs then.
  - Upstream: these commits are PR moves-rwth/caesar#126, which fixes #104. #104 names terminator
    misuse as a concern ("mistakenly using the `post` as the `terminator`"). Neither the PR (no
    review comments) nor any issue discusses the soundness checker ignoring an explicit terminator.

Suggested fix: pass the terminator to `get_approximation`.
- `0` → UNDER
- `\infty` → OVER
- `1` → OVER only for one-bounded gfp
- anything else → UNKNOWN
