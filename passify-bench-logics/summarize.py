#!/usr/bin/env python3
"""Summarize probe_all.py output: one row per (file, proc) with the Z3 logic
classification of the query in passify and no-passify mode.

Usage: summarize.py <probe-out/results.jsonl> <out.csv>
"""

import csv
import json
import re
import sys
from dataclasses import dataclass

# Order in which caesar prints detected theories (by complexity); the first
# detected one is the most specific fragment.
ORDER: list[str] = ["LRA", "LIA", "LIRA", "NRA", "NIA", "NIRA"]

HEADER = re.compile(r"^Probe results for (.*):$")


@dataclass
class Probe:
    quant: bool
    theories: list[str]
    consts: int
    exprs: int

    def label(self) -> str:
        if self.consts == 0:
            return "decided"  # query without free constants, e.g. (not true)
        best = next((t for t in ORDER if t in self.theories), "none")
        return ("Q:" if self.quant else "QF_") + best


def parse(stderr: str) -> dict[str, Probe]:
    out: dict[str, Probe] = {}
    name: str | None = None
    quant = False
    theories: list[str] = []
    consts = 0
    for line in stderr.splitlines():
        if m := HEADER.match(line):
            name = m.group(1).split("::", 1)[1]
            quant, theories, consts = False, [], 0
        elif name is None:
            continue
        elif line.startswith("Has quantifiers:"):
            quant = line.endswith("true")
        elif line.startswith("Detected theories:"):
            rest = line.split(":", 1)[1].strip()
            theories = [] if rest == "(none)" else [t.strip() for t in rest.split(",")]
        elif line.startswith("Number of constants:"):
            consts = int(line.split(":")[1])
        elif line.startswith("Number of expressions:"):
            out[name] = Probe(quant, theories, consts, int(line.split(":")[1]))
            name = None
    return out


def main() -> None:
    rows: dict[tuple[str, str], dict[str, str]] = {}
    with open(sys.argv[1]) as fh:
        for line in fh:
            r = json.loads(line)
            probes = parse(r["stderr"])
            if not probes:
                rows.setdefault((r["file"], "?"), {})[r["mode"]] = (
                    f"no query (exit {r['exit']}, {r['secs']}s)"
                )
            for proc, p in probes.items():
                rows.setdefault((r["file"], proc), {})[r["mode"]] = (
                    f"{p.label()} [{','.join(p.theories) or '-'}] c={p.consts} e={p.exprs}"
                )
    with open(sys.argv[2], "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["file", "proc", "no-passify", "passify"])
        for (f, proc), v in sorted(rows.items()):
            w.writerow([f, proc, v.get("no-passify", ""), v.get("passify", "")])


if __name__ == "__main__":
    main()
