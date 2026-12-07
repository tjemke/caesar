# Drafts for moves-rwth/caesar

All repros were checked on `main` @ `5d45c6428` (default features, bundled Z3 4.15.1).

---

## 1. Comment on #86 (Handle division by zero for non-negative types)

Still reproducible on `main` (5d45c6428). `%` on `UInt` has the same problem: `x % 0` can be negative.

```
proc uint_mod_zero(x: UInt, d: UInt) -> ()
    pre ?(d == 0)
    post ?(true)
{
    var i: Int = x % d
    assert ?(i >= 0)   // counter-example: x = 7719, d = 0
}
```

---

## 2. New issue: List elements are not constrained by their element type

Values read from a list don't satisfy their element type's constraint, so `[]UInt`, `[]UReal`
and `[]EUReal` elements can be negative. This gives spurious counter-examples.

```
proc list_neg(xs: []UInt) -> ()
    pre ?(len(xs) > 0)
    post ?(true)
{
    var x: UInt = select(xs, 0)
    var y: Int = x
    assert ?(y >= 0)   // counter-example: xs = [-1]
}
```

The length of a nested list is affected too:

```
proc nested_list_len(xss: [][]UInt) -> ()
    pre ?(len(xss) > 0)
    post ?(true)
{
    var inner: []UInt = select(xss, 0)
    var l: UInt = len(inner)
    var i: Int = l
    assert ?(i >= 0)   // counter-example: inner list has len = -1
}
```

The same happens for lists returned by procedure calls and domain functions, and for lists bound
by quantifiers.

Cause: `List::smt_invariant` (`z3rro/src/list.rs:266`) only constrains `len`.
`Symbolic::from_dynamic` (`src/smt/symbolic.rs:48`) builds elements with `unchecked_from_int` /
`unchecked_from_real`.

---

## 3. New issue: Soundness check ignores an explicit `@unroll` / `@omega_invariant` terminator

With a calculus annotation, the soundness check classifies `@unroll` as an under- or
over-approximation from the calculus alone. It ignores the explicit terminator, although the
encoding uses it. As a result, an unsound proof is accepted (only a `terminator-mismatch`
warning):

```
@wp
proc unroll_inf_proc() -> ()
    pre 1
    post 1
{
    var b: Bool = true
    @unroll(3, \infty)
    while b { b = true }   // never terminates, so wp = 0, yet: Verified
}
```

And a sound proof is rejected, because Φᵏ(∞) ≥ lfp:

```
@wp
coproc unroll_inf(x: UInt) -> (y: UInt)
    pre 1
    post [y == 0]
{
    y = x
    @unroll(3, \infty)
    while 0 < y { y = 0 }   // "Unsound verification ... wp is under-approximated"
}
```

`@omega_invariant` behaves the same: the program above with `@omega_invariant(n, 1, \infty)`
also verifies, and the coproc with it is also flagged as unsound.

`get_approximation` (`src/proof_rules/unroll.rs:89`; same in `omega.rs:116`) only sees the
fixpoint kind from `infer_fixpoint_kind`, never the terminator. The existing tests don't cover a
calculus annotation combined with a mismatched terminator, and `verify_test` runs with `--werr`.

For `@unroll` this predates #126. The unsound `@wp proc` above verifies on v4.0.2 and v3.0.0
too, with no warning at all (the mismatch was only a `tracing::warn!`). #126 added the only
visible signal. `@omega_invariant` only got a terminator argument in #126.

Possible fix: base the approximation on the terminator (`0` → under, `\infty` → over,
`1` → over for one-bounded gfp, anything else → unknown).
