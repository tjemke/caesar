#!/usr/bin/env python3
"""Run caesar with --z3-probe --no-verify on every passify-bench file, in both
passify modes, and collect the probe output plus the SMT-LIB dumps.

Usage: probe_all.py <caesar> <bench-dir> <out-dir> [jobs]
"""

import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

MODES: dict[str, list[str]] = {"passify": [], "no-passify": ["--no-passify"]}


def run_one(
    caesar: str, bench: Path, out: Path, f: Path, mode: str
) -> dict[str, object]:
    rel = f.relative_to(bench)
    smt_dir = out / "smt" / mode / rel.with_suffix("")
    smt_dir.mkdir(parents=True, exist_ok=True)
    cmd: list[str] = [
        caesar,
        "verify",
        str(f),
        *MODES[mode],
        "--no-slice-error",
        "--z3-probe",
        "--no-verify",
        "--smt-dir",
        str(smt_dir),
        "--timeout",
        "300",
        "--mem",
        "2500",
    ]
    t0 = time.monotonic()
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=360)
        code: int | None = p.returncode
        stdout, stderr = p.stdout, p.stderr
    except subprocess.TimeoutExpired as e:
        code = None
        stdout = (
            (e.stdout or b"").decode()
            if isinstance(e.stdout, bytes)
            else (e.stdout or "")
        )
        stderr = (
            (e.stderr or b"").decode()
            if isinstance(e.stderr, bytes)
            else (e.stderr or "")
        )
    return {
        "file": str(rel),
        "mode": mode,
        "exit": code,
        "secs": round(time.monotonic() - t0, 1),
        "stdout": stdout,
        "stderr": stderr,
    }


def main() -> None:
    caesar, bench, out = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3])
    jobs = int(sys.argv[4]) if len(sys.argv) > 4 else 2
    out.mkdir(parents=True, exist_ok=True)
    files = sorted(bench.rglob("*.heyvl"))
    tasks = [(f, m) for f in files for m in MODES]
    results_path = out / "results.jsonl"
    with ThreadPoolExecutor(jobs) as ex, results_path.open("w") as fh:
        futs = [ex.submit(run_one, caesar, bench, out, f, m) for f, m in tasks]
        for fut in futs:
            r = fut.result()
            fh.write(json.dumps(r) + "\n")
            fh.flush()
            print(
                r["file"], r["mode"], r["exit"], r["secs"], file=sys.stderr, flush=True
            )
    os.sync()


if __name__ == "__main__":
    main()
