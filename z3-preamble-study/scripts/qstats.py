"""Rough structural stats for Caesar SMT-LIB dumps."""

import re
import sys
from pathlib import Path


def stats(path: Path) -> dict[str, int]:
    t = path.read_text()
    body = "\n".join(ln for ln in t.splitlines() if not ln.startswith(";"))
    return {
        "bytes": len(body),
        "decls": len(re.findall(r"^\(declare-fun \S+ \(\)", body, re.M)),
        "funs": len(re.findall(r"^\(declare-fun \S+ \(\S", body, re.M)),
        "asserts": len(re.findall(r"^\(assert", body, re.M)),
        "ite": body.count("(ite "),
        "eq": body.count("(= "),
        "to_real": body.count("to_real"),
        "forall": body.count("(forall"),
        "mul_var": len(re.findall(r"\(\* [a-z_]", body)),
        "datatype": body.count("declare-datatype"),
    }


def main() -> None:
    root = Path(sys.argv[1])
    names = sys.argv[2:]
    keys = [
        "bytes",
        "decls",
        "funs",
        "asserts",
        "ite",
        "eq",
        "to_real",
        "forall",
        "mul_var",
        "datatype",
    ]
    print("file kind " + " ".join(keys))
    for n in names:
        for kind in ("pass", "nopass"):
            fs = list((root / kind / n).rglob("*.smt2"))
            if not fs:
                print(n, kind, "-")
                continue
            s = stats(fs[0])
            print(n, kind, " ".join(str(s[k]) for k in keys))


main()
