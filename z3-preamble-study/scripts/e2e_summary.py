"""Summarize end-to-end runs next to the existing host results.

usage: e2e_summary.py HOST_CSV [NAME=]E2E_CSV ...

NAME= overrides the variant column of that file (for reruns of one variant).
"""

import csv
import re
import statistics as st
import sys
from collections import defaultdict

Rows = list[dict[str, str]]
VARIANTS = ["base", "emulated", "pre_se", "pre_full", "pre_full_c"]


def base_mode(mode: str) -> str:
    return re.sub(r"\s*--z3-seed \d+", "", mode).strip() or "passify"


def solved(r: dict[str, str]) -> bool:
    # a real verdict that matches the expectation; XFAIL timeouts do not count
    return r["status"] in ("pass", "fail") and r["ok"] == "1"


def cell(rs: Rows) -> str:
    if not rs:
        return "-"
    ok = [float(r["wall_s"]) for r in rs if solved(r)]
    bad = sorted({r["status"] for r in rs if not solved(r)} - {"timeout"})
    extra = f" !{','.join(bad)}" if bad else ""
    if not ok:
        return f"0/{len(rs)}{extra}"
    return f"{len(ok)}/{len(rs)} {st.median(ok):.1f}/{max(ok):.1f}{extra}"


def main() -> None:
    host: dict[tuple[str, str], Rows] = defaultdict(list)
    for r in csv.DictReader(open(sys.argv[1])):
        host[(r["file"].split("/")[-1][:-6], base_mode(r["mode"]))].append(r)
    local: dict[tuple[str, str], Rows] = defaultdict(list)
    for arg in sys.argv[2:]:
        name, _, path = arg.rpartition("=")
        for r in csv.DictReader(open(path)):
            local[(r["file"].split("/")[-1][:-6], name or r["variant"])].append(r)
    files = sorted({f for f, _ in local})
    cols = ["host:passify", "host:no-passify"] + VARIANTS
    print("| file | " + " | ".join(cols) + " |")
    print("|---" * (len(cols) + 1) + "|")
    for f in files:
        cells = [cell(host[(f, "passify")]), cell(host[(f, "--no-passify")])]
        cells += [cell(local[(f, v)]) for v in VARIANTS]
        print(f"| {f} | " + " | ".join(cells) + " |")


main()
