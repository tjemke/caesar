#!/usr/bin/env python3
"""Time caesar on .heyvl files with and without passification.

Usage:
  python3 passify_bench.py <path/to/caesar> [PATH ...]
                           [--modes passify,--no-passify] [--reps N]
                           [--timeout S] [--mem MB] [--filter REGEX]
                           [--no-timing] [--csv FILE] [--dry-run]

PATH is a .heyvl file or a directory, searched recursively for *.heyvl
(default: passify-bench/). Files are handled like caesar's integration test
runner (tests/integration.rs) does it, so `tests/` can be passed directly:

  * `// RUN: <cmd>` is the command, with `@caesar` and `@file` substituted.
    Files without a RUN line (like the passify-bench programs) get the
    default `@caesar verify @file`.
  * `// XFAIL: ...` means the command is expected to fail (non-zero exit).
  * `// IGNORE: ...` without a RUN line skips the file. More than one RUN line
    is an error in the test runner; such files are skipped here as well.

Modes: `passify` adds no flag (passification is on by default), any other mode
string is passed to caesar as flags, e.g. "--no-passify" or
"--no-passify --no-boolify". The mode flags, `--mem`, `--timing` and, if the
RUN line has no `--timeout` of its own, `--timeout`, are inserted right after
`@file`, so they reach caesar also inside `bash -c '... | grep -q ...'` RUN
lines. The process group is killed when it outlives timeout + 30s.

Runs are sequential and interleaved (rep -> file -> mode), so slow drift of the
machine hits all modes alike. One CSV row is appended per run, immediately, so
an interrupted run keeps its results:

  file, mode, rep, status, expected, ok, exit, wall_s, user_s, sys_s,
  maxrss_mb, t_<span> ..., timings

status is pass (exit 0), fail (other exit), timeout (caesar exit 2,
"Timed out", "Interrupted" or killed by us), memout (exit 3) or crash (killed
by a signal). expected is pass or fail (XFAIL), ok says whether they match.
For `grep -q` RUN lines, exit is grep's, and a run that lasts as long as
caesar's --timeout counts as timeout (grep swallows caesar's own message).

Where the time goes (--timing, on by default): caesar's `--timing` sums the
active time of each tracing span by span name over the whole run and prints it
at exit. Spans are info level, so caesar runs with RUST_LOG=caesar=info (the
log lines go to the discarded stderr; use --no-timing to compare wall clock
without that overhead). Spans nest: `item` is one whole verification task
(one per proc) and contains passify, vcgen, unfolding, translation to Z3, SAT
check etc. The t_<span> columns are milliseconds for the main spans; the
`timings` column holds all spans as JSON. caesar prints timings only when it
exits normally, so timeouts/memouts and `2>&1 | grep` RUN lines have none.

Examples:
  python3 passify_bench.py ./caesar --reps 3 --csv bench.csv
  python3 passify_bench.py ./caesar tests --timeout 60 --csv suite.csv
"""

import argparse
import csv
import json
import os
import re
import shlex
import signal
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
COMMAND = re.compile(r"//\s*(RUN|XFAIL|IGNORE): (.*)")
TIMINGS = re.compile(r"^Timings: \{(.*)\}$", re.M)
TIMING_ENTRY = re.compile(r'"([^"]+)": "(\d+)"')

# spans that get their own CSV column (milliseconds); everything is in `timings`
SPANS = [
    "parse",
    "init_distributions",
    "item",
    "desugar_spec_calls",
    "passify",
    "prepare_slicing",
    "vcgen",
    "apply_subst",
    "unfolding",
    "boolify",
    "relationalize",
    "translation to Z3",
    "simplify query",
    "slice_failing_binary_search",
    "at most n statements",
    "SAT check",
]
# spans shown in the breakdown at the end
BREAKDOWN = SPANS


def span_col(span):
    return "t_" + span.replace(" ", "_")


FIELDS = [
    "file",
    "mode",
    "rep",
    "status",
    "expected",
    "ok",
    "exit",
    "wall_s",
    "user_s",
    "sys_s",
    "maxrss_mb",
    *map(span_col, SPANS),
    "timings",
]


def collect(paths, filter_re):
    files = []
    for p in paths:
        if os.path.isdir(p):
            for root, _, names in os.walk(p):
                files += [os.path.join(root, n) for n in names if n.endswith(".heyvl")]
        else:
            files.append(p)
    # paths relative to the repo when inside it, so CSVs from different cwds match
    def rel(f):
        f = os.path.abspath(f)
        return os.path.relpath(f, HERE) if f.startswith(HERE + os.sep) else f

    files = sorted(set(rel(f) for f in files))
    if filter_re:
        files = [f for f in files if re.search(filter_re, f)]
    return files


def parse_case(path):
    """(command template, expected) or (None, reason) to skip the file."""
    with open(os.path.join(HERE, path)) as f:
        cmds = COMMAND.findall(f.read())
    runs = [arg.rstrip("\r") for kind, arg in cmds if kind == "RUN"]
    xfail = any(kind == "XFAIL" for kind, _ in cmds)
    ignore = any(kind == "IGNORE" for kind, _ in cmds)
    if len(runs) > 1:
        return None, "multiple RUN lines"
    if not runs and ignore:
        return None, "IGNORE"
    return (runs[0] if runs else "@caesar verify @file"), ("fail" if xfail else "pass")


def build_command(
    template: str, caesar: str, path: str, mode: str, args: argparse.Namespace
) -> list[str]:
    flags = [] if mode == "passify" else mode.split()
    # A mode flag replaces the RUN line's own copy (e.g. zeroconf's --z3-seed 1,
    # brp2's --no-slice-error): caesar rejects repeated flags with exit 2, which
    # would count as a timeout.
    for i, flag in enumerate(flags):
        if not flag.startswith("--"):
            continue
        takes_value = i + 1 < len(flags) and not flags[i + 1].startswith("--")
        value = r"\s+[^\s']+" if takes_value else ""
        template = re.sub(rf"\s{re.escape(flag)}{value}(?=[\s']|$)", "", template)
    flags += ["--mem", str(args.mem)]
    if args.timing:
        flags.append("--timing")
    if "--timeout" not in template:
        flags += ["--timeout", str(args.timeout)]
    # like integration.rs: plain text substitution, then shlex
    cmd = template.replace("@caesar", caesar).replace("@file", " ".join([path] + flags))
    return shlex.split(cmd)


def run(argv, env, hard_timeout):  # cwd is the repo root, file paths are relative to it
    """Run argv in its own process group. Returns (exit, killed, wall, rusage,
    stdout, stderr). stdout/stderr go through temp files, not pipes, since
    caesar's info logging can be large."""
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        start = time.perf_counter()
        proc = subprocess.Popen(
            argv, stdout=out, stderr=err, env=env, cwd=HERE, start_new_session=True
        )
        killed = threading.Event()

        def kill():
            killed.set()
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass

        timer = threading.Timer(hard_timeout, kill)
        timer.start()
        try:
            _, status, rusage = os.wait4(proc.pid, 0)
        finally:
            timer.cancel()
        wall = time.perf_counter() - start
        proc.returncode = os.waitstatus_to_exitcode(status)  # keep Popen quiet
        out.seek(0)
        err.seek(0)
        return (
            proc.returncode,
            killed.is_set(),
            wall,
            rusage,
            out.read().decode(errors="replace"),
            err.read().decode(errors="replace"),
        )


def caesar_timeout(argv):
    """The --timeout caesar gets (the last one wins), also inside `bash -c`."""
    found = re.findall(r"--timeout[ =](\d+)", " ".join(argv))
    return int(found[-1]) if found else 30  # caesar's default


def classify(code, killed, output, wall, timeout):
    # `bash -c 'caesar ... | grep -q ...'` RUN lines hide caesar's exit code and
    # output: grep just exits 1. Running into caesar's timeout is the only sign
    # that it was a timeout and not a real fail.
    piped = code in (0, 1) and wall >= 0.98 * timeout
    if killed or code == 2 or "Timed out after" in output or code == 130 or piped:
        return "timeout"
    if code == 3:
        return "memout"
    if code < 0:
        return "crash"
    return "pass" if code == 0 else "fail"


def parse_timings(stderr):
    """{span: nanoseconds} from caesar's last `Timings: {...}` line."""
    found = TIMINGS.findall(stderr)
    if not found:
        return {}
    return {k: int(v) for k, v in TIMING_ENTRY.findall(found[-1])}


def fmt_s(x):
    return "-" if x is None else f"{x:.2f}"


def median_or_none(xs):
    return statistics.median(xs) if xs else None


def summarize(rows, files, modes):
    by = defaultdict(list)
    for r in rows:
        by[r["file"], r["mode"]].append(r)

    def status_of(rs):
        sts = sorted({r["status"] for r in rs})
        return sts[0] if len(sts) == 1 else "/".join(sts)

    print("\n== wall clock, median over reps (s); speedup = time(other mode) / time(first mode)")
    w = max([len(f) for f in files] + [4])
    head = f"{'file':<{w}}" + "".join(f" {m[:22]:>22}" for m in modes)
    if len(modes) > 1:
        head += "".join(f" {'x ' + m[:10]:>12}" for m in modes[1:])
    print(head)
    disagree, unexpected = [], []
    for f in files:
        cells, med = [], {}
        for m in modes:
            rs = by.get((f, m), [])
            if not rs:
                cells.append("")
                continue
            st = status_of(rs)
            med[m] = median_or_none([r["_wall"] for r in rs if r["status"] == st])
            cells.append(f"{fmt_s(med[m])} {st}" if st in ("pass", "fail") else st)
            if any(not r["_ok"] for r in rs):
                unexpected.append(f"{f} [{m}]: {st}, expected {rs[0]['expected']}")
        sts = {status_of(by[f, m]) for m in modes if by.get((f, m))}
        if len(sts) > 1:
            disagree.append(f"{f}: " + ", ".join(f"{m}={status_of(by[f, m])}" for m in modes if by.get((f, m))))
        line = f"{f:<{w}}" + "".join(f" {c:>22}" for c in cells)
        base = med.get(modes[0])
        for m in modes[1:]:
            ratio = med.get(m) / base if base and med.get(m) is not None and len(sts) == 1 else None
            line += f" {'' if ratio is None else f'{ratio:.2f}x':>12}"
        print(line)

    # where the time goes: sum of median span times over files that finished
    # (pass/fail, no timeout) in every mode with timings, so the modes are
    # compared on the same files
    common = [
        f
        for f in files
        if all(
            by.get((f, m))
            and all(r["_timings"] and r["status"] in ("pass", "fail") for r in by[f, m])
            for m in modes
        )
    ]
    if common:
        print(f"\n== caesar --timing, summed over {len(common)} files with timings in every mode (s)")
        print(f"{'span':<28}" + "".join(f" {m[:22]:>22}" for m in modes))
        for span in ["wall (total)"] + BREAKDOWN:
            vals = []
            for m in modes:
                tot = 0.0
                for f in common:
                    if span == "wall (total)":
                        xs = [r["_wall"] for r in by[f, m]]
                    else:
                        xs = [r["_timings"].get(span, 0) / 1e9 for r in by[f, m]]
                    tot += statistics.median(xs)
                vals.append(tot)
            if any(vals):
                print(f"{span:<28}" + "".join(f" {v:>22.3f}" for v in vals))
        print(
            "(spans nest: `item` is one verification task and contains the rows below it;\n"
            " the SAT checks mostly run inside the error slicing spans)"
        )

    if disagree:
        print("\n== modes disagree on the status:")
        print("\n".join("  " + d for d in disagree))
    if unexpected:
        print("\n== not the expected result:")
        print("\n".join("  " + u for u in unexpected))


def main():
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("caesar", help="path to the caesar binary")
    ap.add_argument("paths", nargs="*", default=[os.path.join(HERE, "passify-bench")])
    ap.add_argument("--modes", default="passify,--no-passify", help="comma separated (default: %(default)s)")
    ap.add_argument("--reps", type=int, default=1, help="runs per file and mode (default: %(default)s)")
    ap.add_argument("--timeout", type=int, default=60, help="caesar --timeout in s, unless the RUN line sets one (default: %(default)s)")
    ap.add_argument("--mem", type=int, default=8000, help="caesar --mem in MB (default: %(default)s)")
    ap.add_argument("--filter", help="only files whose path matches this regex")
    ap.add_argument("--no-timing", dest="timing", action="store_false", help="don't pass --timing / RUST_LOG")
    ap.add_argument("--csv", default="passify-bench.csv", help="output CSV, appended to (default: %(default)s)")
    ap.add_argument("--dry-run", action="store_true", help="print the commands only")
    args = ap.parse_args()

    caesar = os.path.abspath(args.caesar)
    modes = [m.strip() for m in args.modes.split(",") if m.strip()]
    env = dict(os.environ, NO_COLOR="1")
    if args.timing:
        env["RUST_LOG"] = "caesar=info"
    else:
        env.pop("RUST_LOG", None)

    cases = []
    for f in collect(args.paths, args.filter):
        template, expected = parse_case(f)
        if template is None:
            print(f"skip {f}: {expected}", file=sys.stderr)
            continue
        cases.append((f, template, expected))
    if not cases:
        sys.exit("no files to run")

    if args.dry_run:
        for f, template, expected in cases:
            for m in modes:
                print(f"[{m}] expect {expected}: {shlex.join(build_command(template, caesar, f, m, args))}")
        return

    new = not os.path.exists(args.csv) or os.path.getsize(args.csv) == 0
    out = open(args.csv, "a", newline="")
    writer = csv.DictWriter(out, FIELDS, extrasaction="ignore")
    if new:
        writer.writeheader()

    rows = []
    total = len(cases) * len(modes) * args.reps
    n = 0
    try:
        for rep in range(args.reps):
            for f, template, expected in cases:
                for m in modes:
                    n += 1
                    argv = build_command(template, caesar, f, m, args)
                    limit = caesar_timeout(argv)
                    code, killed, wall, ru, stdout, stderr = run(argv, env, limit + 30)
                    status = classify(code, killed, stdout + stderr, wall, limit)
                    timings = parse_timings(stderr)
                    # XFAIL only asks for a non-zero exit, so a timeout counts too
                    ok = status == "pass" if expected == "pass" else status != "pass"
                    row = dict(
                        file=f,
                        mode=m,
                        rep=rep,
                        status=status,
                        expected=expected,
                        ok=int(ok),
                        exit=code,
                        wall_s=f"{wall:.3f}",
                        user_s=f"{ru.ru_utime:.3f}",
                        sys_s=f"{ru.ru_stime:.3f}",
                        maxrss_mb=f"{ru.ru_maxrss / 1024:.1f}",
                        timings=json.dumps(timings) if timings else "",
                        _wall=wall,
                        _timings=timings,
                        _ok=ok,
                    )
                    for s in SPANS:
                        row[span_col(s)] = f"{timings[s] / 1e6:.1f}" if s in timings else ""
                    writer.writerow(row)
                    out.flush()
                    rows.append(row)
                    sat = f" SAT {timings['SAT check'] / 1e9:.2f}s" if "SAT check" in timings else ""
                    flag = "" if ok else f"  <-- expected {expected}"
                    print(f"[{n}/{total}] {f} [{m}] {status} {wall:.2f}s{sat}{flag}", flush=True)
    except KeyboardInterrupt:
        print("\ninterrupted, summarizing what ran so far", file=sys.stderr)
    finally:
        out.close()

    if rows:
        summarize(rows, [c[0] for c in cases], modes)
        print(f"\nrows appended to {args.csv}")


if __name__ == "__main__":
    main()
