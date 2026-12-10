"""Summarize smtvar.py CSVs: solved/total, median and max wall time per variant."""

import csv
import statistics as st
import sys
from collections import defaultdict

rows = list(csv.DictReader(open(sys.argv[1])))
variants = sys.argv[2].split(",")
d: dict[str, dict[str, list[dict[str, str]]]] = defaultdict(lambda: defaultdict(list))
for r in rows:
    d[r["dump"].split(".")[0]][r["variant"]].append(r)


def cell(rs: list[dict[str, str]]) -> str:
    if not rs:
        return "-"
    ok = [float(r["wall_s"]) for r in rs if r["result"] in ("sat", "unsat")]
    if not ok:
        return f"0/{len(rs)}"
    return f"{len(ok)}/{len(rs)} {st.median(ok):.1f}/{max(ok):.1f}"


print("file".ljust(29) + "".join(v.rjust(20) for v in variants))
for f in sorted(d):
    print(f.ljust(29) + "".join(cell(d[f][v]).rjust(20) for v in variants))
