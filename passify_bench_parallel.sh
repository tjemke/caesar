#!/usr/bin/env bash
# Run passify_bench.py in parallel with GNU parallel: one job per (file, mode),
# one CSV per job, merged into $OUT/passify-bench.csv at the end.
#
# Usage:
#   [JOBS=N] [CAESAR=path] [OUT=dir] ./passify_bench_parallel.sh [PATH ...]
#
#   PATH    .heyvl files or directories (default: passify-bench)
#   JOBS    parallel jobs (default: min(physical cores / 2, available RAM GB / 8))
#   CAESAR  caesar binary (default: target-linux/release/caesar)
#   OUT     output directory, must not exist yet (default: runs-<timestamp>)
#
# Each job runs caesar with passify_bench.py's defaults (--timeout 60,
# --mem 8000, timing on), so keep JOBS below the free physical cores and
# JOBS * 8 GB below the free memory. Resume an interrupted run with
# `parallel --resume --joblog $OUT/joblog ...` (same command, same file list).

set -euo pipefail

MODES=(passify --no-passify --no-slice-error '--no-passify --no-slice-error')

cd "$(dirname "$0")"
CAESAR=${CAESAR:-target-linux/release/caesar}
OUT=${OUT:-runs-$(date +%Y%m%d-%H%M%S)}
[ $# -gt 0 ] || set -- passify-bench

for p in "$@"; do
    case $p in
        -h | --help) sed -n '2,/^$/s/^# \{0,1\}//p' "$0"; exit 0 ;;
        *) [ -e "$p" ] || { echo "no such file or directory: $p" >&2; exit 1; } ;;
    esac
done

command -v parallel >/dev/null || { echo "GNU parallel not found" >&2; exit 1; }
[ -x "$CAESAR" ] || { echo "caesar binary not found: $CAESAR" >&2; exit 1; }
[ ! -e "$OUT" ] || { echo "$OUT already exists" >&2; exit 1; }

if [ -z "${JOBS:-}" ]; then
    cores=$(lscpu -p=CORE,SOCKET | grep -v '^#' | sort -u | wc -l)
    mem_gb=$(awk '/MemAvailable/ { print int($2 / 1024 / 1024) }' /proc/meminfo)
    JOBS=$(( cores / 2 < mem_gb / 8 ? cores / 2 : mem_gb / 8 ))
    [ "$JOBS" -ge 1 ] || JOBS=1
fi

bar=()
[ -t 2 ] && bar=(--bar)

mkdir -p "$OUT/csv"
find "$@" -name '*.heyvl' | sort > "$OUT/files.txt"
echo "$(wc -l < "$OUT/files.txt") files x ${#MODES[@]} modes, $JOBS jobs, caesar $CAESAR, output in $OUT"

parallel --will-cite -j "$JOBS" --shuf ${bar[@]+"${bar[@]}"} --joblog "$OUT/joblog" \
    python3 passify_bench.py "$CAESAR" {1} --modes={2} --csv "$OUT/csv/{#}.csv" \
    '>' "$OUT/csv/{#}.log" '2>&1' \
    :::: "$OUT/files.txt" ::: "${MODES[@]}" || echo "some jobs failed, see $OUT/joblog" >&2

# keep the header once
awk 'FNR > 1 || NR == 1' "$OUT"/csv/*.csv > "$OUT/passify-bench.csv"
echo "$(( $(wc -l < "$OUT/passify-bench.csv") - 1 )) rows in $OUT/passify-bench.csv"
