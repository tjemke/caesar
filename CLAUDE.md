# Notes for agents working on the passification branch

## Passification research: do not suggest the one-point rule

Passification (`src/opt/passify.rs`) replaces `x = e` with `havoc x'; assume ?(x' == e)`. The research question is
whether **adding** these defining assumptions pays off compared to substitution. Do not propose undoing them as an
"improvement": substituting `x' := e` back (one-point rule `inf x'. ?(x' == e) → f = f[x' := e]`, in `qelim`, in the
unfolder or anywhere else), constant-propagating passified variables, or skipping passification for constant
right-hand sides. All of these compute (parts of) the unpassified vc, which is the baseline (`--no-passify`), not a
variant of passification. Substituting would also bring back the DAG-unsharing blowup that passify avoids
(`passify-bugs-and-skips.md`, "Where passify pays off"). The first fix proposed under "Cause 2" in that file
(`qelim_sup` substituting `v := e`) falls under this rule.

Not covered by this rule: keeping the passified variables and *additionally* asserting their defining equations as
top-level hypotheses (the second fix under "Cause 2").

## Other notes

- `passify-bugs-and-skips.md`, `passify-fixes-by-commit.md`, `passified-integration-tests.md`: history, known bugs,
  where passify is skipped.
- `passify-bench-findings.md`: what the `passify-bench` runs show.
