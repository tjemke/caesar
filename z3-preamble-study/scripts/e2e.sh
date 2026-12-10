#!/usr/bin/env bash
# End-to-end caesar runs through /work/passify_bench.py with experiment env vars.
# usage: e2e.sh OUTDIR SEEDS(e.g. "1 2 3") FILE... ; variants come from $VARIANTS
# (space-separated names defined below), modes from $MODES (default: passify only)
set -eu
S=/tmp/claude-1000/-work/563900d9-17c6-42a8-a4b1-03812d513bd4/scratchpad
out=$1; seeds=$2; shift 2
mkdir -p $out/csv
declare -A ENV=(
  [base]=""
  [emulated]="CAESAR_PROVER_MODE=emulated"
  [pre_se]="CAESAR_PRETACTIC=solve-eqs"
  [pre_full]="CAESAR_PRETACTIC=simplify,propagate-values,ctx-simplify,solve-eqs,elim-uncnstr"
  [simp]="CAESAR_Z3_SIMPLIFIER_SCOPE=final CAESAR_Z3_SIMPLIFIER=${SIMP_CHAIN:-propagate-values,solve-eqs,elim-unconstrained}"
)
MODES=${MODES:-passify}
jobs=$out/jobs.txt; : > $jobs
for f in "$@"; do for v in ${VARIANTS:-base emulated pre_se pre_full}; do for m in $MODES; do for s in $seeds; do
  if [ "$m" = passify ]; then mode="--z3-seed $s"; else mode="$m --z3-seed $s"; fi
  tag=$(basename $f .heyvl)-$v-$(echo "$m" | tr -d ' -')-$s
  echo "cd /work && env ${ENV[$v]} python3 passify_bench.py ${BIN:-$S/caesar-exp} $f --modes='$mode' --mem 3000 --csv $out/csv/$v@$tag.csv > $out/csv/$v@$tag.log 2>&1"
done; done; done; done | shuf --random-source=<(yes) > $jobs
echo "$(wc -l < $jobs) jobs"
xargs -d '\n' -P ${JOBS:-3} -I{} bash -c {} < $jobs
for f in $out/csv/*.csv; do v=$(basename $f | cut -d@ -f1); awk -v v=$v -F, 'NR==1{print "variant," $0; next} {print v "," $0}' $f; done | awk 'NR==1 || !/^[a-z]+,file,/' > $out/all.csv
echo "$(($(wc -l < $out/all.csv) - 1)) rows"
