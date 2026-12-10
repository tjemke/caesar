#!/usr/bin/env python3
"""Collect Z3's auto-config static features for every dumped SMT-LIB query.

Each query gets `:timeout 1` and a `(push)` before `(check-sat)`, so Z3 takes
the incremental path that caesar uses, configures the SMT kernel (printing the
static features at verbose 1000) and stops right away.

Usage: features.py <z3run> <smt-root> <out.csv>
"""

import csv
import re
import subprocess
import sys
import tempfile
from pathlib import Path

KEYS: list[str] = [
    "HAS_INT",
    "HAS_REAL",
    "HAS_RATIONAL",
    "NUM_NON_LINEAR",
    "NUM_QUANTIFIERS",
    "NUM_THEORIES",
]
FEATURE = re.compile(r"^([A-Z_]+(?:_[A-Za-z-]+)?) (\d+)$")


def features(z3run: str, smt: Path) -> dict[str, str]:
    text = smt.read_text()
    text = re.sub(r"\(set-option :timeout \d+\)", "(set-option :timeout 1)", text)
    text = text.replace("(check-sat)", "(push)\n(check-sat)")
    with tempfile.NamedTemporaryFile("w", suffix=".smt2") as tmp:
        tmp.write(text)
        tmp.flush()
        try:
            p = subprocess.run(
                [z3run, tmp.name], capture_output=True, text=True, timeout=300
            )
            out = p.stdout + p.stderr
        except subprocess.TimeoutExpired:
            return {"error": "timeout"}
    block = out.split("BEGIN_PRIMITIVE_STATIC_FEATURES", 1)
    if len(block) < 2:
        return {"error": "no features"}
    feats: dict[str, str] = {}
    families: list[str] = []
    for line in block[1].split("END_PRIMITIVE_STATIC_FEATURES", 1)[0].splitlines():
        m = FEATURE.match(line.strip())
        if not m:
            continue
        k, v = m.groups()
        if k in KEYS:
            feats[k] = v
        if k.startswith("NUM_TERMS_") and v != "0":
            families.append(k.removeprefix("NUM_TERMS_"))
    feats["families"] = "+".join(sorted(families))
    return feats


def classify(f: dict[str, str]) -> str:
    if "error" in f:
        return f["error"]
    i, r = f.get("HAS_INT") == "1", f.get("HAS_REAL") == "1"
    sort = "IRA" if i and r else "IA" if i else "RA" if r else "-"
    lin = "N" if f.get("NUM_NON_LINEAR", "0") != "0" else "L"
    q = "" if f.get("NUM_QUANTIFIERS", "0") == "0" else "Q:"
    return f"{q}{lin}{sort}" if sort != "-" else "no arith"


def main() -> None:
    z3run, root, out = sys.argv[1], Path(sys.argv[2]), sys.argv[3]
    with open(out, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["mode", "query", "z3_class", "families", *KEYS])
        for smt in sorted(root.rglob("*.smt2")):
            mode = smt.relative_to(root).parts[0]
            f = features(z3run, smt)
            w.writerow(
                [mode, smt.name, classify(f), f.get("families", "")]
                + [f.get(k, "") for k in KEYS]
            )
            fh.flush()
            print(mode, smt.name, classify(f), file=sys.stderr, flush=True)


if __name__ == "__main__":
    main()
