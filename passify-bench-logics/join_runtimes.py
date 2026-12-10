#!/usr/bin/env python3
"""Join the Z3 arithmetic classification of each passify-bench query with the
measured runtimes and summarize the passify slowdown per fragment transition.

Usage: join_runtimes.py <passify-bench.csv> <z3-autoconfig-features.csv>
                        <z3-probes.csv> <out-per-file.csv> [--slice-error]

Only the `--no-slice-error` runs are used unless --slice-error is given (then
only the slice-error runs). Timeouts count as the timeout (60 s), so medians
including them are lower bounds.
"""

import csv
import math
import re
import statistics
import sys
from collections import defaultdict
from dataclasses import dataclass, field

TIMEOUT_S = 60.0


@dataclass
class Runs:
    wall: list[float] = field(default_factory=list)
    sat_ms: list[float] = field(default_factory=list)  # solved runs only
    solved: int = 0
    total: int = 0
    statuses: dict[str, int] = field(default_factory=lambda: defaultdict(int))


def base(path: str) -> str:
    return path.rsplit("/", 1)[-1].removesuffix(".heyvl")


def family(name: str) -> str:
    return re.sub(r"_?\d+$", "", name)


def load_runs(path: str, slice_error: bool) -> dict[tuple[str, str], Runs]:
    runs: dict[tuple[str, str], Runs] = defaultdict(Runs)
    with open(path) as fh:
        for r in csv.DictReader(fh):
            if ("--no-slice-error" in r["mode"]) == slice_error:
                continue
            mode = "no-passify" if "--no-passify" in r["mode"] else "passify"
            x = runs[(base(r["file"]), mode)]
            x.total += 1
            x.statuses[r["status"]] += 1
            solved = r["ok"] == "1" and r["status"] in ("pass", "fail")
            wall = float(r["wall_s"]) if r["wall_s"] else TIMEOUT_S
            x.wall.append(wall if solved else max(wall, TIMEOUT_S))
            if solved:
                x.solved += 1
                if r["t_SAT_check"]:
                    x.sat_ms.append(float(r["t_SAT_check"]))
    return runs


def load_classes(features: str, probes: str) -> dict[tuple[str, str], str]:
    cls: dict[tuple[str, str], str] = {}
    with open(features) as fh:
        for r in csv.DictReader(fh):
            name = r["query"].split(".heyvl::")[0]
            c = r["z3_class"]
            if c in ("no features", "no arith"):
                c = "decided"
            elif "array" in r["families"]:
                c += "+lists"
            cls[(name, r["mode"])] = c
    # probes mark constant-free queries as decided even where features failed
    with open(probes) as fh:
        for r in csv.DictReader(fh):
            name = base(r["file"])
            for mode in ("no-passify", "passify"):
                if r[mode].startswith("decided"):
                    cls[(name, mode)] = "decided"
                if r[mode].startswith("no query (exit 1"):
                    cls[(name, mode)] = "parse error"
    return cls


def consts(probes: str) -> dict[tuple[str, str], int]:
    out: dict[tuple[str, str], int] = {}
    with open(probes) as fh:
        for r in csv.DictReader(fh):
            for mode in ("no-passify", "passify"):
                m = re.search(r"c=(\d+)", r[mode])
                if m:
                    out[(base(r["file"]), mode)] = int(m.group(1))
    return out


def med(xs: list[float]) -> float | None:
    return statistics.median(xs) if xs else None


def gmean(xs: list[float]) -> float | None:
    xs = [x for x in xs if x > 0]
    return math.exp(sum(map(math.log, xs)) / len(xs)) if xs else None


def fmt(x: float | None, nd: int = 2) -> str:
    return "" if x is None else f"{x:.{nd}f}"


def main() -> None:
    bench, features, probes, out = sys.argv[1:5]
    slice_error = "--slice-error" in sys.argv
    runs = load_runs(bench, slice_error)
    cls = load_classes(features, probes)
    nconst = consts(probes)
    names = sorted({n for n, _ in runs})

    # fill unclassified (too large to build) from the family's other instances
    fam_cls: dict[tuple[str, str], set[str]] = defaultdict(set)
    for (n, m), c in cls.items():
        if c not in ("decided", "parse error"):
            fam_cls[(family(n), m)].add(c)
    extrapolated: set[tuple[str, str]] = set()
    for n in names:
        for m in ("no-passify", "passify"):
            if (n, m) not in cls and len(fam_cls[(family(n), m)]) == 1:
                cls[(n, m)] = next(iter(fam_cls[(family(n), m)]))
                extrapolated.add((n, m))

    rows: list[dict[str, str]] = []
    groups: dict[str, list[dict[str, str]]] = defaultdict(list)
    for n in names:
        a, b = runs[(n, "no-passify")], runs[(n, "passify")]
        ca, cb = cls.get((n, "no-passify"), "?"), cls.get((n, "passify"), "?")
        noop = family(n) in (
            "nondet_brp",
            "nondet_geo_grid",
            "nondet_grid",
            "nondet_grow",
            "coupon_collector",
            "lshift",
            "rshift",
        )  # whole task falls back (findings file)
        trans = "passify no-op" if noop else f"{ca} -> {cb}"
        ma, mb = med(a.wall), med(b.wall)
        sa, sb = med(a.sat_ms), med(b.sat_ms)
        row = {
            "file": n,
            "transition": trans,
            "extrapolated": "yes"
            if {(n, "no-passify"), (n, "passify")} & extrapolated
            else "",
            "consts_np": str(nconst.get((n, "no-passify"), "")),
            "consts_p": str(nconst.get((n, "passify"), "")),
            "solved_np": f"{a.solved}/{a.total}",
            "solved_p": f"{b.solved}/{b.total}",
            "med_wall_np": fmt(ma),
            "med_wall_p": fmt(mb),
            "wall_ratio": fmt(mb / ma if ma and mb else None),
            "med_sat_ms_np": fmt(sa, 0),
            "med_sat_ms_p": fmt(sb, 0),
            "sat_ratio": fmt(sb / sa if sa and sb else None),
        }
        rows.append(row)
        groups[trans].append(row)

    with open(out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

    print(
        "transition | files | solved np | solved p | gmean wall ratio | "
        "gmean SAT ratio (both solved) | max wall ratio"
    )
    for t, rs in sorted(groups.items()):

        def tot(k: str) -> str:
            s = [tuple(map(int, r[k].split("/"))) for r in rs]
            return f"{sum(x for x, _ in s)}/{sum(y for _, y in s)}"

        wr = [float(r["wall_ratio"]) for r in rs if r["wall_ratio"]]
        sr = [float(r["sat_ratio"]) for r in rs if r["sat_ratio"]]
        print(
            f"{t} | {len(rs)} | {tot('solved_np')} | {tot('solved_p')} | "
            f"{fmt(gmean(wr))} | {fmt(gmean(sr))} (n={len(sr)}) | "
            f"{fmt(max(wr) if wr else None)}"
        )


if __name__ == "__main__":
    main()
