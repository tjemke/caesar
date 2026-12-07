#!/usr/bin/env python3
"""Find the smallest k for which Caesar verifies the k-induction benchmarks.

Usage: python3 find_k.py <path/to/caesar> [--max-k N] [--timeout S] [FAMILY ...]

Prints K and K_TIMEOUT dicts to paste into gen_tedds.py. K holds the smallest
k that verified; K_TIMEOUT holds, for instances where Caesar refuted all
smaller k and then timed out, the k it timed out on. Caesar is run with its defaults
(passification on) unless extra flags are given via --flags.
"""

import argparse
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gen_tedds as G  # noqa: E402

KFAMS = ["brp", "geo_grid", "rabin", "multiply", "nondet_brp", "nondet_geo_grid"]


def verify(caesar, path, timeout, flags):
    try:
        p = subprocess.run([caesar, "verify", path, "--timeout", str(timeout), *flags],
                           capture_output=True, text=True, timeout=timeout + 30)
    except subprocess.TimeoutExpired:
        return "timeout"
    out = p.stdout + p.stderr
    if p.returncode == 0 and "Verified" in out:
        return "verified"
    if "Counter-example" in out or "counter-example" in out:
        return "refuted"
    if "Timed out" in out:
        return "timeout"
    return "error: " + out.strip().splitlines()[-1][:200] if out.strip() else "error"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("caesar")
    ap.add_argument("families", nargs="*", default=KFAMS)
    ap.add_argument("--max-k", type=int, default=80)
    ap.add_argument("--timeout", type=int, default=60)
    ap.add_argument("--flags", default="", help="extra caesar flags, e.g. --no-passify")
    args = ap.parse_args()
    flags = args.flags.split()
    result, timeouts = {}, {}
    with tempfile.TemporaryDirectory() as d:
        for fam in args.families:
            result[fam], timeouts[fam] = {}, {}
            for p in G.PARAMS[fam]:
                found = None
                for k in range(1, args.max_k + 1):
                    G.K.setdefault(fam, {})[p] = k
                    (name, text, _), = G.instances(fam, p)
                    path = os.path.join(d, name + ".heyvl")
                    with open(path, "w", encoding="utf-8") as f:
                        f.write(text)
                    st = verify(args.caesar, path, args.timeout, flags)
                    print(f"{fam} {p} k={k}: {st}", file=sys.stderr, flush=True)
                    if st == "verified":
                        found = k
                        break
                    if st == "timeout":
                        timeouts[fam][p] = k
                    if st != "refuted":  # timeout/error: larger k only gets harder
                        break
                if found is not None:
                    result[fam][p] = found
    print("K = {")
    for fam, ks in result.items():
        print(f"    {fam!r}: {ks!r},")
    print("}")
    print("K_TIMEOUT = {")
    for fam, ks in timeouts.items():
        if ks:
            print(f"    {fam!r}: {ks!r},")
    print("}")


if __name__ == "__main__":
    main()
