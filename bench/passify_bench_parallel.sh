#!/usr/bin/env bash
# Run passify_bench.py in parallel with GNU parallel: one job per (file, mode,
# Z3 seed), one CSV per job, merged into $OUT/passify-bench.csv at the end.
#
# Usage:
#   [SEEDS=N] [JOBS=N] [CAESAR=path] [OUT=dir] ./passify_bench_parallel.sh [PATH ...]
#   ./passify_bench_parallel.sh --merge DIR
#
#   PATH    .heyvl files or directories (default: bench/passify)
#   SEEDS   Z3 seeds per file and mode, 1..N via caesar's --z3-seed (default: 25);
#           0 runs each mode once with Z3's default seed
#   JOBS    parallel jobs (default: min(physical cores / 2, available RAM GB / 8))
#   CAESAR  caesar binary (default: target-linux/release/caesar in the repo root)
#   OUT     output directory, must not exist yet (default: ./runs-<timestamp>)
#
# The seed is part of the mode string in the CSV ("--no-passify --z3-seed 3";
# plain passify is "--z3-seed 3"). Each job runs caesar with passify_bench.py's
# defaults (--timeout 60, --mem 8000, timing on), so keep JOBS below the free
# physical cores and JOBS * 8 GB below the free memory. Resume an interrupted run with
# `parallel --resume --joblog $OUT/joblog ...` (same command, same file list).
# --merge DIR only (re)builds DIR/passify-bench.csv from DIR/csv/*.csv.

set -euo pipefail

# Passify variants: baseline, legacy default, no-abort, no-abort with passified
# distributions, full with kept distributions, full. On the bench files, every
# other flag combination gives the same query as one of these. Opposite-direction
# assumes stay kept even in "full": no bench file has one, and passifying them
# times out even on toy programs.
PASSIFY_MODES=(
    --no-passify
    ''
    '--passify-preset no-abort'
    '--passify-preset no-abort --passify-dists passify'
    '--passify-preset full --passify-opposite-assume keep --passify-dists keep'
    '--passify-preset full --passify-opposite-assume keep'
)
# each with and without error slicing; "passify" means no flags at all
MODES=()
for m in "${PASSIFY_MODES[@]}"; do
    MODES+=("${m:-passify}")
    MODES+=("${m:+$m }--no-slice-error")
done

# Concatenate the per-job CSVs, keeping one header. A full run has tens of
# thousands of them, too many to pass as arguments to one command, so find
# batches them.
merge() {
    local dir=$1 first
    first=$(find "$dir/csv" -name '*.csv' -size +0 -print -quit)
    [ -n "$first" ] || { echo "no CSVs in $dir/csv" >&2; return 1; }
    {
        head -n 1 "$first"
        find "$dir/csv" -name '*.csv' -exec tail -q -n +2 {} +
    } > "$dir/passify-bench.csv"
    echo "$(( $(wc -l < "$dir/passify-bench.csv") - 1 )) rows in $dir/passify-bench.csv"
}

if [ "${1:-}" = --merge ]; then
    [ $# -eq 2 ] && [ -d "$2/csv" ] || { echo "usage: $0 --merge DIR (with DIR/csv)" >&2; exit 1; }
    merge "$2"
    exit
fi

SEEDS=${SEEDS:-25}
HERE=$(cd "$(dirname "$0")" && pwd)
[ $# -gt 0 ] || set -- "$HERE/passify"

# CAESAR, OUT and PATH arguments are relative to the caller's directory;
# defaults are relative to this script
paths=()
for p in "$@"; do
    case $p in
        -h | --help) sed -n '2,/^$/s/^# \{0,1\}//p' "$0"; exit 0 ;;
        *) [ -e "$p" ] || { echo "no such file or directory: $p" >&2; exit 1; }
           paths+=("$(realpath "$p")") ;;
    esac
done
set -- "${paths[@]}"
CAESAR=$(realpath -m "${CAESAR:-$HERE/../target-linux/release/caesar}")
OUT=$(realpath -m "${OUT:-runs-$(date +%Y%m%d-%H%M%S)}")
cd "$HERE"

command -v parallel >/dev/null || { echo "GNU parallel not found" >&2; exit 1; }
[ -x "$CAESAR" ] || { echo "caesar binary not found: $CAESAR" >&2; exit 1; }
[ ! -e "$OUT" ] || { echo "$OUT already exists" >&2; exit 1; }
[[ $SEEDS =~ ^[0-9]+$ ]] || { echo "SEEDS must be a number: $SEEDS" >&2; exit 1; }

# passify_bench.py's "passify" mode means no flags, so a seeded passify mode is
# just the seed flag
runs=()
for mode in "${MODES[@]}"; do
    if [ "$SEEDS" -eq 0 ]; then
        runs+=("$mode")
        continue
    fi
    for seed in $(seq 1 "$SEEDS"); do
        if [ "$mode" = passify ]; then
            runs+=("--z3-seed $seed")
        else
            runs+=("$mode --z3-seed $seed")
        fi
    done
done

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
echo "$(wc -l < "$OUT/files.txt") files x ${#MODES[@]} modes x $SEEDS seeds = $(( $(wc -l < "$OUT/files.txt") * ${#runs[@]} )) runs, $JOBS jobs, caesar $CAESAR, output in $OUT"

parallel --will-cite -j "$JOBS" --shuf ${bar[@]+"${bar[@]}"} --joblog "$OUT/joblog" \
    python3 passify_bench.py "$CAESAR" {1} --modes={2} --csv "$OUT/csv/{#}.csv" \
    '>' "$OUT/csv/{#}.log" '2>&1' \
    :::: "$OUT/files.txt" ::: "${runs[@]}" || echo "some jobs failed, see $OUT/joblog" >&2

merge "$OUT"
