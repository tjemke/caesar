#!/usr/bin/env bash
# usage: sweep.sh FILELIST KIND(pass|nopass) VARIANTS SEEDS OUTDIR
set -eu
S=/tmp/claude-1000/-work/563900d9-17c6-42a8-a4b1-03812d513bd4/scratchpad
list=$1; kind=$2; variants=$3; seeds=$4; out=$5
mkdir -p $out
while read -r b; do
  f=$(find $S/dumps/$kind/$b -name "*.smt2" | head -1)
  [ -n "$f" ] || { echo "no dump for $b" >&2; continue; }
  grep -v "^(set-option :timeout\|^(check-sat)\|^;" "$f" > $S/q/$b.$kind.smt2
  echo $b
done < $list | xargs -P 3 -I{} python3 $S/smtvar.py $S/z3drv/z3drv $S/q/{}.$kind.smt2 $out/{}.$kind.csv --seeds $seeds --variants $variants --tmpdir $S/tmp
awk 'FNR > 1 || NR == 1' $out/*.csv > $out/all.csv
