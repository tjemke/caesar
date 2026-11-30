#!/usr/bin/env python3
"""Turn branchsearch.py results into one explorable HTML page.

Usage:
  python3 plotsearch.py SEARCH_DIR_OR_CSV [MORE ...] [--target S] [--out FILE]

Each argument is a branchsearch.py output directory (its search.csv is read)
or a CSV file directly; several are shown together, told apart by a
"dataset" column. The page embeds the data and loads Plotly from a CDN, so it
needs internet access when opened, nothing else.

Views:
  Parity      t_passify against t_no_passify (log-log); diagonal = equal
              runtime, dashed lines at 2x and 4x apart, timeouts drawn as x
  Explore     any column against any other, coloured by a third; integer
              parameters get jitter and a median line per value. Derived
              columns: log2_ratio = log2(t_passify / t_no_passify) (> 0:
              --no-passify faster), log2_paths, branches/joins/SSA per
              assignment, ...

Columns come in groups, kept apart in every picker and axis title:
  generator parameters  branchgen.py's knobs (branch_ratio, const_ratio, ...):
                        how a test program was made, unknown for a real program
  code stats            counted on the program text (branchgen's `// stat`
                        lines): what a heuristic inside caesar could look at
  measured by caesar    from caesar's output (ssa_meas_max: versions in the
                        passified core)
  outcome               the runtimes and their ratio
Columns without a value in any row (e.g. code stats added after an old
search.csv was written) are left out.
  Sizes       both modes' runtime against --units for one shape (all
              parameters but units), from the size-ladder rungs
  Noise       re-measured programs (repeats > 1): first single run against the
              median of the re-measurement (only for CSVs with "repeats")
  Table       sortable list of the programs, closest to equal runtime first

Global filters (dataset, phase, timeouts, slower-mode time, genargs regex)
apply to every view. Clicking a point or a table row shows the program's
details and the commands to regenerate and verify it.
"""

import argparse
import csv
import json
import math
import os
import re
import sys

FLOOR = 0.05  # same floor as branchsearch.py: startup noise
PLOTLY = "https://cdn.jsdelivr.net/npm/plotly.js-dist-min@2.35.2/plotly.min.js"

NUM = [
    "n",
    "repeats",
    "score",
    "t_passify",
    "t_no_passify",
    "ssa_meas_max",
    "units",
    "path_len",
    "branch_ratio",
    "depth",
    "vars",
    "dup",
    "touch",
    "const_ratio",
    "copy_ratio",
    "flip_ratio",
    "nondet_ratio",
    "gen_seed",
    "assigns",
    "branches",
    "max_writes_per_var",
    "max_ssa_per_var",
    "total_ssa",
    "joins",
    # newer branchgen stats; absent (None) in older search.csv files
    "ifs",
    "flips",
    "nondets",
    "max_depth",
    "written_vars",
    "const_assigns",
    "copy_assigns",
    "expr_assigns",
    "expr_operands",
]
STR = ["phase", "v_passify", "v_no_passify", "file", "genargs"]


def num(s):
    try:
        return float(s)
    except (TypeError, ValueError):
        return None


def load(path, label):
    if os.path.isdir(path):
        path = os.path.join(path, "search.csv")
    rows = []
    with open(path, newline="") as fh:
        for r in csv.DictReader(fh):
            if r.get("n") == "n":  # header repeated by an appended run
                continue
            d = {k: num(r.get(k)) for k in NUM}
            d.update({k: r.get(k) or "" for k in STR})
            d["dataset"] = label
            if d["repeats"] is None:
                d["repeats"] = 1
            d["coproc"] = 1 if r.get("coproc") == "True" else 0
            d["passify_timed_out"] = r.get("passify_timed_out") == "True"
            d["no_passify_timed_out"] = r.get("no_passify_timed_out") == "True"
            try:  # paths can have 80+ digits: log2 of the exact integer
                p = int(r["paths"])
                d["log2_paths"] = math.log2(p) if p > 0 else 0.0
            except (KeyError, ValueError):
                d["log2_paths"] = None
            if d["t_passify"] is None or d["t_no_passify"] is None:
                continue
            rows.append(d)
    return rows


def derive(d):
    tp, tn = d["t_passify"], d["t_no_passify"]
    d["log2_ratio"] = math.log2(max(tp, FLOOR) / max(tn, FLOOR))
    d["abs_log2_ratio"] = abs(d["log2_ratio"])
    d["t_slow"] = max(tp, tn)
    d["t_sum"] = tp + tn
    a = d["assigns"] or 0
    d["branches_per_assign"] = (
        d["branches"] / a if a and d["branches"] is not None else None
    )
    d["joins_per_assign"] = d["joins"] / a if a and d["joins"] is not None else None
    d["ssa_per_assign"] = (
        d["total_ssa"] / a if a and d["total_ssa"] is not None else None
    )
    w = d["max_writes_per_var"]
    d["ssa_over_writes"] = (
        d["max_ssa_per_var"] / w if w and d["max_ssa_per_var"] is not None else None
    )
    cr, cp = d["const_ratio"], d["copy_ratio"]
    d["const_plus_copy"] = cr + cp if cr is not None and cp is not None else None
    # code-side counterparts of the generator ratios
    share = lambda k, total: d[k] / total if total and d[k] is not None else None  # noqa: E731
    d["program_vars"] = d["vars"]
    d["const_share"] = share("const_assigns", a)
    d["copy_share"] = share("copy_assigns", a)
    d["operands_per_expr"] = share("expr_operands", d["expr_assigns"])
    d["flip_share"] = share("flips", d["branches"])
    d["nondet_share"] = share("nondets", d["branches"])
    d["written_share"] = share("written_vars", d["vars"])
    # phase without ladder rung / round number: random/u16 -> random, bisect3 -> bisect
    d["phase_group"] = re.sub(r"\d+$", "", d["phase"].split("/")[0]) or "?"
    tout = d["passify_timed_out"] or d["no_passify_timed_out"]
    d["timeout"] = (
        "both"
        if d["passify_timed_out"] and d["no_passify_timed_out"]
        else "passify"
        if d["passify_timed_out"]
        else "no-passify"
        if tout
        else "none"
    )
    d["winner"] = (
        "passify"
        if d["log2_ratio"] < 0
        else "no-passify"
        if d["log2_ratio"] > 0
        else "tie"
    )
    # shape = everything but the size: one curve in the Sizes view
    d["shape"] = (
        d["dataset"] + " | " + re.sub(r"--units \d+ ?", "", d["genargs"]).strip()
    )
    return d


# (key, label, columns): the numeric columns by where they come from
GROUPS = [
    (
        "outcome",
        "outcome",
        [
            "t_passify",
            "t_no_passify",
            "log2_ratio",
            "abs_log2_ratio",
            "t_slow",
            "t_sum",
        ],
    ),
    (
        "code",
        "code stats (observable in any program)",
        [
            "assigns",
            "branches",
            "ifs",
            "flips",
            "nondets",
            "max_depth",
            "program_vars",
            "written_vars",
            "joins",
            "log2_paths",
            "max_writes_per_var",
            "max_ssa_per_var",
            "total_ssa",
            "const_assigns",
            "copy_assigns",
            "expr_assigns",
            "expr_operands",
            "branches_per_assign",
            "joins_per_assign",
            "ssa_per_assign",
            "ssa_over_writes",
            "const_share",
            "copy_share",
            "operands_per_expr",
            "flip_share",
            "nondet_share",
            "written_share",
        ],
    ),
    ("caesar", "measured by caesar", ["ssa_meas_max"]),
    (
        "gen",
        "generator parameters (not observable)",
        [
            "units",
            "path_len",
            "branch_ratio",
            "depth",
            "vars",
            "dup",
            "touch",
            "const_ratio",
            "copy_ratio",
            "const_plus_copy",
            "flip_ratio",
            "nondet_ratio",
            "coproc",
            "gen_seed",
        ],
    ),
    ("run", "run", ["repeats", "n"]),
]
COLS_NUM = [c for _, _, cs in GROUPS for c in cs]
COLS_CAT = ["phase_group", "dataset", "timeout", "winner"]
COLS_STR = ["phase", "genargs", "file", "v_passify", "v_no_passify", "shape"]


def main():
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument(
        "inputs", nargs="+", help="branchsearch.py output dirs or search.csv files"
    )
    ap.add_argument(
        "--target",
        type=float,
        default=None,
        help="the search's --target in seconds (drawn as guide lines)",
    )
    ap.add_argument(
        "--out",
        default=None,
        help="output HTML (default: explore.html in the first dir)",
    )
    a = ap.parse_args()

    rows = []
    for p in a.inputs:
        label = os.path.basename(
            os.path.normpath(p if os.path.isdir(p) else os.path.dirname(p) or p)
        )
        rows += load(p, label)
    if not rows:
        sys.exit("no rows")
    rows = [derive(d) for d in rows]
    data = {c: [d.get(c) for d in rows] for c in COLS_NUM + COLS_CAT + COLS_STR}
    have = {c for c in COLS_NUM if any(v is not None for v in data[c])}
    groups = [(k, label, [c for c in cs if c in have]) for k, label, cs in GROUPS]
    meta = dict(
        num=[c for _, _, cs in groups for c in cs],
        groups=[g for g in groups if g[2]],
        cat=COLS_CAT,
        target=a.target,
        floor=FLOOR,
        sources=[os.path.abspath(p) for p in a.inputs],
    )

    out = a.out or os.path.join(
        a.inputs[0]
        if os.path.isdir(a.inputs[0])
        else os.path.dirname(a.inputs[0]) or ".",
        "explore.html",
    )
    blob = json.dumps(
        dict(data=data, meta=meta), separators=(",", ":"), allow_nan=False, default=str
    ).replace("</", "<\\/")
    with open(out, "w") as fh:
        fh.write(PAGE.replace("__PLOTLY__", PLOTLY).replace("__DATA__", blob))
    print(f"{len(rows)} rows -> {out}")


PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Passify Search Explorer</title>
<script src="__PLOTLY__"></script>
<style>
:root {
  --bg: #fbfbfa; --panel: #ffffff; --fg: #1d1d1f; --muted: #6b6b70; --line: #e2e2e5;
  --accent: #2f6fdb; --grid: #ececef; --pass: #2f6fdb; --nopass: #d9622b; --sel: #111;
}
@media (prefers-color-scheme: dark) {
  :root:not([data-theme="light"]) {
    --bg: #161618; --panel: #1e1e21; --fg: #ececee; --muted: #9a9aa2; --line: #333338;
    --accent: #6ea1ff; --grid: #2a2a2e; --pass: #6ea1ff; --nopass: #ff8f5a; --sel: #fff;
  }
}
:root[data-theme="dark"] {
  --bg: #161618; --panel: #1e1e21; --fg: #ececee; --muted: #9a9aa2; --line: #333338;
  --accent: #6ea1ff; --grid: #2a2a2e; --pass: #6ea1ff; --nopass: #ff8f5a; --sel: #fff;
}
* { box-sizing: border-box; }
body { margin: 0; background: var(--bg); color: var(--fg);
  font: 14px/1.45 system-ui, -apple-system, "Segoe UI", sans-serif; }
header { padding: 14px 20px 6px; }
h1 { font-size: 18px; margin: 0 0 2px; }
.sub { color: var(--muted); font-size: 13px; }
.bar { display: flex; flex-wrap: wrap; gap: 8px 16px; align-items: center; padding: 8px 20px;
  border-bottom: 1px solid var(--line); }
.bar label { color: var(--muted); font-size: 13px; display: inline-flex; gap: 6px; align-items: center; }
select, input[type=text], input[type=number] { background: var(--panel); color: var(--fg);
  border: 1px solid var(--line); border-radius: 6px; padding: 4px 6px; font: inherit; font-size: 13px; }
input[type=number] { width: 80px; }
input[type=text] { width: 220px; }
.chips { display: inline-flex; flex-wrap: wrap; gap: 4px; }
.chip { border: 1px solid var(--line); border-radius: 999px; padding: 2px 9px; font-size: 12px;
  cursor: pointer; user-select: none; background: var(--panel); }
.chip.off { opacity: .4; text-decoration: line-through; }
nav { display: flex; gap: 2px; padding: 0 20px; border-bottom: 1px solid var(--line); overflow-x: auto; }
nav button { background: none; border: none; color: var(--muted); font: inherit; padding: 10px 12px;
  cursor: pointer; border-bottom: 2px solid transparent; white-space: nowrap; }
nav button.on { color: var(--fg); border-bottom-color: var(--accent); }
main { display: grid; grid-template-columns: minmax(0, 1fr) 340px; gap: 0; }
@media (max-width: 1000px) { main { grid-template-columns: minmax(0, 1fr); } }
.view { padding: 12px 20px; min-width: 0; }
.view > .ctl { display: flex; flex-wrap: wrap; gap: 8px 16px; margin-bottom: 8px; align-items: center; }
.plot { width: 100%; height: 640px; }
@media (max-width: 700px) { .plot { height: 440px; } }
aside { border-left: 1px solid var(--line); padding: 12px 16px; background: var(--panel); min-width: 0; }
@media (max-width: 1000px) { aside { border-left: none; border-top: 1px solid var(--line); } }
aside h2 { font-size: 14px; margin: 0 0 8px; }
aside .empty { color: var(--muted); font-size: 13px; }
dl { display: grid; grid-template-columns: auto 1fr; gap: 2px 10px; margin: 0 0 10px; font-size: 13px; }
dt { color: var(--muted); } dd { margin: 0; overflow-wrap: anywhere; }
pre { background: var(--bg); border: 1px solid var(--line); border-radius: 6px; padding: 8px;
  font-size: 12px; white-space: pre-wrap; overflow-wrap: anywhere; margin: 4px 0 6px; }
.btn { background: var(--panel); color: var(--fg); border: 1px solid var(--line); border-radius: 6px;
  padding: 3px 9px; font: inherit; font-size: 12px; cursor: pointer; }
.btn:hover { border-color: var(--accent); }
.note { color: var(--muted); font-size: 12px; margin: 6px 0; }
table { border-collapse: collapse; width: 100%; font-size: 12.5px; }
th, td { text-align: left; padding: 4px 8px; border-bottom: 1px solid var(--line); vertical-align: top; }
th { cursor: pointer; color: var(--muted); font-weight: 600; position: sticky; top: 0; background: var(--bg); }
td.num { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
td.args { font-family: ui-monospace, monospace; font-size: 11.5px; overflow-wrap: anywhere; }
tr:hover td { background: var(--panel); cursor: pointer; }
tr.sel td { outline: 1px solid var(--accent); }
.tablewrap { max-height: 680px; overflow: auto; }
.stats { font-size: 13px; color: var(--muted); }
</style>
</head>
<body>
<header>
  <h1>Passify search explorer</h1>
  <div class="sub" id="sub"></div>
</header>
<div class="bar" id="filters">
  <label>datasets <span class="chips" id="f-dataset"></span></label>
  <label>phases <span class="chips" id="f-phase"></span></label>
  <label>timeouts <select id="f-timeout">
    <option value="all">show all</option><option value="one">hide both-timed-out</option>
    <option value="none">hide any timeout</option></select></label>
  <label>slower mode ≥ <input type="number" id="f-min" min="0" step="0.05" value="0"> s</label>
  <label>|log2 ratio| ≤ <input type="number" id="f-maxr" min="0" step="0.25" placeholder="any"></label>
  <label>args regex <input type="text" id="f-re" placeholder="e.g. --depth [34]"></label>
  <span class="stats" id="count"></span>
</div>
<nav id="tabs"></nav>
<main>
  <div>
    <section class="view" data-tab="Parity">
      <div class="ctl">
        <label>colour <select id="p-color"></select></label>
        <label><input type="checkbox" id="p-guides" checked> 2×/4× guides</label>
      </div>
      <div class="plot" id="p-plot"></div>
      <div class="note">Below the diagonal --no-passify is slower, above it passify is slower.
        x markers: a run timed out (time = the timeout, ratio a lower bound).</div>
    </section>
    <section class="view" data-tab="Explore">
      <div class="ctl">
        <label>x <select id="e-x"></select></label>
        <label><input type="checkbox" id="e-xlog"> log</label>
        <label>y <select id="e-y"></select></label>
        <label><input type="checkbox" id="e-ylog"> log</label>
        <label>colour <select id="e-color"></select></label>
        <label><input type="checkbox" id="e-med" checked> median per x value</label>
        <label><input type="checkbox" id="e-jit" checked> jitter integer x</label>
      </div>
      <div class="plot" id="e-plot"></div>
      <div class="note">log2_ratio = log2(t_passify / t_no_passify), times floored at __FLOOR__s:
        &gt; 0 means --no-passify is faster. The median line appears when x has at most 40 distinct values.</div>
      <div class="note">Generator parameters only say how a test program was made; a heuristic inside
        caesar can look at code stats only (e.g. const_share instead of const_ratio,
        ssa_per_assign instead of branch_ratio).</div>
    </section>
    <section class="view" data-tab="Sizes">
      <div class="ctl">
        <label>shape <select id="s-shape" style="max-width: 640px"></select></label>
        <button class="btn" id="s-prev">◀</button><button class="btn" id="s-next">▶</button>
        <label>order <select id="s-order">
          <option value="close">closest to equal first</option>
          <option value="sizes">most sizes first</option>
          <option value="cross">winner changes with size</option></select></label>
      </div>
      <div class="plot" id="s-plot"></div>
      <div class="note">Shapes with at least 3 measured sizes (all parameters but --units equal).
        Clicking a point elsewhere selects its shape here.</div>
    </section>
    <section class="view" data-tab="Noise">
      <div class="plot" id="n-plot"></div>
      <div class="note" id="n-note"></div>
    </section>
    <section class="view" data-tab="Table">
      <div class="ctl"><span class="stats" id="t-info"></span></div>
      <div class="tablewrap"><table id="t-table"></table></div>
    </section>
  </div>
  <aside id="detail"><h2>Selected program</h2><div class="empty">Click a point or a table row.</div></aside>
</main>
<script>
const {data: D, meta: M} = __DATA__;
const N = D.n.length;
const css = v => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
const PAL = ["#2f6fdb", "#d9622b", "#2a9d6f", "#a35bd6", "#c9a227", "#d6457e", "#4aa7c9", "#7c8a3a",
             "#8a5a3a", "#5a6fd6", "#999999", "#3aa39a"];
const fmt = (v, d = 3) => v == null ? "–" : (Math.abs(v) >= 1000 ? v.toFixed(0) : (+v).toFixed(d));
const tout = i => D.timeout[i] !== "none";
let sel = null;
const meaningful = i => !tout(i) && D.t_slow[i] >= 2 * M.floor;  // else both are startup noise

// ---------- filters ----------
const uniq = c => [...new Set(D[c])].sort();
const off = {dataset: new Set(), phase_group: new Set()};
function chips(id, col) {
  const el = document.getElementById(id);
  for (const v of uniq(col)) {
    const b = document.createElement("span");
    b.className = "chip"; b.textContent = v;
    b.onclick = () => { off[col].has(v) ? off[col].delete(v) : off[col].add(v);
                        b.classList.toggle("off"); render(); };
    el.appendChild(b);
  }
}
chips("f-dataset", "dataset"); chips("f-phase", "phase_group");
if (uniq("dataset").length < 2) document.getElementById("f-dataset").parentElement.style.display = "none";
["f-timeout", "f-min", "f-maxr", "f-re"].forEach(id =>
  document.getElementById(id).addEventListener("input", () => render()));

function filtered() {
  const to = document.getElementById("f-timeout").value;
  const mn = +document.getElementById("f-min").value || 0;
  const mr = document.getElementById("f-maxr").value;
  let re = null;
  try { const s = document.getElementById("f-re").value; re = s ? new RegExp(s) : null; } catch (e) {}
  const idx = [];
  for (let i = 0; i < N; i++) {
    if (off.dataset.has(D.dataset[i]) || off.phase_group.has(D.phase_group[i])) continue;
    if (to === "one" && D.timeout[i] === "both") continue;
    if (to === "none" && tout(i)) continue;
    if (D.t_slow[i] < mn) continue;
    if (mr !== "" && D.abs_log2_ratio[i] > +mr) continue;
    if (re && !re.test(D.genargs[i])) continue;
    idx.push(i);
  }
  document.getElementById("count").textContent = `${idx.length} of ${N} measurements`;
  return idx;
}

// ---------- shared plotting helpers ----------
function hover(i) {
  return `passify ${fmt(D.t_passify[i])}s` +
    `${["passify", "both"].includes(D.timeout[i]) ? " (timeout)" : ""}<br>` +
    `no-passify ${fmt(D.t_no_passify[i])}s${["no-passify", "both"].includes(D.timeout[i]) ? " (timeout)" : ""}<br>` +
    `log2 ratio ${fmt(D.log2_ratio[i], 2)}  ·  ${D.phase[i]}  ·  x${D.repeats[i]}<br>` +
    D.genargs[i].replace(/(.{1,70})(\s|$)/g, "$1<br>");
}
const HOV = Array.from({length: N}, (_, i) => hover(i));

function baseLayout(extra) {
  const fg = css("--fg"), grid = css("--grid"), line = css("--line");
  return Object.assign({
    paper_bgcolor: "rgba(0,0,0,0)", plot_bgcolor: "rgba(0,0,0,0)",
    font: {color: fg, family: "system-ui, sans-serif", size: 12},
    margin: {l: 64, r: 16, t: 12, b: 52}, hovermode: "closest",
    legend: {orientation: "h", y: -0.12, font: {size: 11}},
    xaxis: {gridcolor: grid, zerolinecolor: line, linecolor: line},
    yaxis: {gridcolor: grid, zerolinecolor: line, linecolor: line},
  }, extra || {});
}
// colour traces: categorical columns -> one trace per value, numeric -> colour scale
function colouredTraces(idx, col, xy, extraMarker) {
  const sym = i => tout(i) ? "x" : "circle";
  if (M.cat.includes(col)) {
    const vals = [...new Set(idx.map(i => D[col][i]))].sort();
    return vals.map((v, k) => {
      const ii = idx.filter(i => D[col][i] === v);
      const [x, y] = xy(ii);
      return {type: "scattergl", mode: "markers", name: String(v), x, y, customdata: ii,
              text: ii.map(i => HOV[i]), hovertemplate: "%{text}<extra></extra>",
              marker: Object.assign({size: 6, opacity: .7, color: PAL[k % PAL.length], symbol: ii.map(sym)}, extraMarker)};
    });
  }
  const [x, y] = xy(idx);
  const c = idx.map(i => D[col][i]);
  const diverging = col === "log2_ratio";
  let cmin, cmax;
  if (diverging) { const m = Math.max(1, ...c.map(Math.abs).filter(isFinite)); cmin = -m; cmax = m; }
  return [{type: "scattergl", mode: "markers", name: col, x, y, customdata: idx, showlegend: false,
           text: idx.map(i => HOV[i]), hovertemplate: "%{text}<extra></extra>",
           marker: Object.assign({size: 6, opacity: .75, color: c, symbol: idx.map(sym),
             colorscale: diverging ? [[0, "#2f6fdb"], [.5, "#d8d8d8"], [1, "#d9622b"]] : "Viridis",
             cmin, cmax, colorbar: {title: {text: title(col), side: "right"}, thickness: 12}}, extraMarker)}];
}
function selTrace(x, y) {
  return {type: "scatter", mode: "markers", x: [x], y: [y], hoverinfo: "skip", showlegend: false,
          marker: {size: 16, color: "rgba(0,0,0,0)", line: {color: css("--sel"), width: 2}}};
}
function hookClick(el) {
  if (el._hooked) return;
  el._hooked = true;
  el.on("plotly_click", ev => {
    const p = ev.points.find(p => p.customdata != null);
    if (p != null) select(Array.isArray(p.customdata) ? p.customdata[0] : p.customdata);
  });
}
// column pickers list the columns by group (generator parameters vs code stats, ...)
const GROUP = {};
for (const [k, , cs] of M.groups) for (const c of cs) GROUP[c] = k;
const SHORT = {code: "code stat", caesar: "measured by caesar", gen: "generator param", run: "run"};
const title = c => SHORT[GROUP[c]] ? `${c} <span style="color:${css("--muted")}">· ${SHORT[GROUP[c]]}</span>` : c;
const PICK = [["cat", "categories", M.cat], ...M.groups];
function options(id, groups, def) {
  const s = document.getElementById(id);
  const opt = c => `<option${c === def ? " selected" : ""}>${c}</option>`;
  s.innerHTML = groups.map(([, label, cs]) => `<optgroup label="${label}">${cs.map(opt).join("")}</optgroup>`).join("");
  s.addEventListener("input", () => render());
}

// ---------- Parity ----------
options("p-color", PICK, "phase_group");
document.getElementById("p-guides").addEventListener("input", () => render());
function parity(idx) {
  const col = document.getElementById("p-color").value;
  const traces = colouredTraces(idx, col, ii => [ii.map(i => D.t_passify[i]), ii.map(i => D.t_no_passify[i])]);
  const all = idx.flatMap(i => [D.t_passify[i], D.t_no_passify[i]]).filter(v => v > 0);
  const lo = Math.max(1e-3, Math.min(...all, 1) / 1.5), hi = Math.max(...all, 1) * 1.5;
  const muted = css("--muted");
  const shapes = [{type: "line", x0: lo, y0: lo, x1: hi, y1: hi, line: {color: muted, width: 1.5}}];
  if (document.getElementById("p-guides").checked)
    for (const f of [2, 4]) for (const g of [f, 1 / f])
      shapes.push({type: "line", x0: lo, y0: lo * g, x1: hi, y1: hi * g,
                   line: {color: muted, width: 1, dash: f === 2 ? "dash" : "dot"}});
  if (M.target) {
    shapes.push({type: "line", x0: M.target, x1: M.target, y0: lo, y1: hi, line: {color: muted, width: 1, dash: "longdash"}});
    shapes.push({type: "line", y0: M.target, y1: M.target, x0: lo, x1: hi, line: {color: muted, width: 1, dash: "longdash"}});
  }
  if (sel != null) traces.push(selTrace(D.t_passify[sel], D.t_no_passify[sel]));
  const L = baseLayout({shapes,
    annotations: [
      {x: Math.log10(lo * 1.3), y: Math.log10(hi / 1.3), xref: "x", yref: "y", text: "passify faster", showarrow: false, font: {color: muted}, xanchor: "left"},
      {x: Math.log10(hi / 1.3), y: Math.log10(lo * 1.3), xref: "x", yref: "y", text: "--no-passify faster", showarrow: false, font: {color: muted}, xanchor: "right"}]});
  L.xaxis = Object.assign(L.xaxis, {type: "log", title: "t_passify [s]", range: [Math.log10(lo), Math.log10(hi)], constrain: "domain"});
  L.yaxis = Object.assign(L.yaxis, {type: "log", title: "t_no_passify [s]", range: [Math.log10(lo), Math.log10(hi)], scaleanchor: "x", constrain: "domain"});
  const el = document.getElementById("p-plot");
  Plotly.react(el, traces, L, {responsive: true, displaylogo: false});
  hookClick(el);
}

// ---------- Explore ----------
options("e-x", M.groups, "branches_per_assign");
options("e-y", M.groups, "log2_ratio");
options("e-color", PICK, "phase_group");
["e-xlog", "e-ylog", "e-med", "e-jit"].forEach(id => document.getElementById(id).addEventListener("input", () => render()));
function explore(idx) {
  const xc = document.getElementById("e-x").value, yc = document.getElementById("e-y").value;
  const xlog = document.getElementById("e-xlog").checked, ylog = document.getElementById("e-ylog").checked;
  idx = idx.filter(i => D[xc][i] != null && D[yc][i] != null && (!xlog || D[xc][i] > 0) && (!ylog || D[yc][i] > 0));
  const xs = new Set(idx.map(i => D[xc][i]));
  const discrete = xs.size <= 40;
  const integer = discrete && [...xs].every(v => Number.isInteger(v));
  const step = integer && document.getElementById("e-jit").checked ? 0.3 : 0;
  // deterministic jitter, so points do not jump on every redraw
  const jit = i => step ? (((i * 2654435761) % 1000) / 1000 - .5) * step : 0;
  const traces = colouredTraces(idx, document.getElementById("e-color").value,
    ii => [ii.map(i => D[xc][i] + jit(i)), ii.map(i => D[yc][i])]);
  if (discrete && document.getElementById("e-med").checked) {
    const groups = {};
    for (const i of idx) (groups[D[xc][i]] ||= []).push(D[yc][i]);
    const ks = Object.keys(groups).map(Number).sort((a, b) => a - b);
    const med = ks.map(k => { const v = groups[k].sort((a, b) => a - b); return v[(v.length - 1) >> 1]; });
    traces.push({type: "scatter", mode: "lines+markers", name: "median", x: ks, y: med,
                 line: {color: css("--fg"), width: 2}, marker: {size: 5, color: css("--fg")},
                 text: ks.map(k => `n=${groups[k].length}`), hovertemplate: "median %{y:.3f} at %{x} (%{text})<extra></extra>"});
  }
  if (sel != null && D[xc][sel] != null) traces.push(selTrace(D[xc][sel] + jit(sel), D[yc][sel]));
  const L = baseLayout();
  L.xaxis = Object.assign(L.xaxis, {title: title(xc), type: xlog ? "log" : "linear"});
  L.yaxis = Object.assign(L.yaxis, {title: title(yc), type: ylog ? "log" : "linear"});
  if (yc === "log2_ratio") L.shapes = [{type: "line", xref: "paper", x0: 0, x1: 1, y0: 0, y1: 0, line: {color: css("--muted"), width: 1}}];
  const el = document.getElementById("e-plot");
  Plotly.react(el, traces, L, {responsive: true, displaylogo: false});
  hookClick(el);
}

// ---------- Sizes ----------
let shapeList = [], shapeIdx = 0;
function buildShapes(idx) {
  const by = {};
  for (const i of idx) (by[D.shape[i]] ||= []).push(i);
  const order = document.getElementById("s-order").value;
  shapeList = Object.entries(by).map(([s, ii]) => {
    const units = new Set(ii.map(i => D.units[i]));
    const fin = ii.filter(meaningful);
    const best = Math.min(...fin.map(i => D.abs_log2_ratio[i]), 99);
    const signs = new Set(ii.map(i => Math.sign(D.log2_ratio[i])));
    return {s, ii, sizes: units.size, best, cross: signs.has(1) && signs.has(-1)};
  }).filter(o => o.sizes >= 3);
  if (order === "sizes") shapeList.sort((a, b) => b.sizes - a.sizes || a.best - b.best);
  else if (order === "cross") shapeList.sort((a, b) => (b.cross - a.cross) || a.best - b.best);
  else shapeList.sort((a, b) => a.best - b.best);
  const s = document.getElementById("s-shape");
  const keep = shapeList[shapeIdx] && shapeList[shapeIdx].s;
  s.innerHTML = shapeList.map((o, k) =>
    `<option value="${k}">${o.cross ? "⇄ " : ""}[${o.sizes} sizes, best |log2| ${fmt(o.best, 2)}] ${o.s.replace(/</g, "&lt;")}</option>`).join("");
  const k = shapeList.findIndex(o => o.s === keep);
  shapeIdx = k >= 0 ? k : 0;
  s.value = shapeIdx;
}
document.getElementById("s-shape").addEventListener("input", e => { shapeIdx = +e.target.value; render(); });
document.getElementById("s-order").addEventListener("input", () => { shapeIdx = 0; render(); });
document.getElementById("s-prev").onclick = () => { shapeIdx = Math.max(0, shapeIdx - 1); render(); };
document.getElementById("s-next").onclick = () => { shapeIdx = Math.min(shapeList.length - 1, shapeIdx + 1); render(); };
function sizes(idx) {
  buildShapes(idx);
  const el = document.getElementById("s-plot");
  const o = shapeList[shapeIdx];
  if (!o) { Plotly.react(el, [], baseLayout({annotations: [{text: "no shape with ≥ 3 sizes under the current filters", showarrow: false, xref: "paper", yref: "paper", x: .5, y: .5}]})); return; }
  // one point per size: prefer re-measured (median) rows, then the latest
  const per = {};
  for (const i of o.ii) { const u = D.units[i], j = per[u];
    if (j == null || D.repeats[i] > D.repeats[j] || (D.repeats[i] === D.repeats[j] && D.n[i] > D.n[j])) per[u] = i; }
  const us = Object.keys(per).map(Number).sort((a, b) => a - b), ii = us.map(u => per[u]);
  const mk = (col, flag, name, color) => ({type: "scatter", mode: "lines+markers", name, x: us,
    y: ii.map(i => D[col][i]), customdata: ii, text: ii.map(i => HOV[i]), hovertemplate: "%{text}<extra></extra>",
    line: {color, width: 2}, marker: {size: 8, color, symbol: ii.map(i => [flag, "both"].includes(D.timeout[i]) ? "x" : "circle")}});
  const traces = [mk("t_passify", "passify", "passify", css("--pass")), mk("t_no_passify", "no-passify", "--no-passify", css("--nopass"))];
  const L = baseLayout();
  L.xaxis = Object.assign(L.xaxis, {title: "--units", type: "log"});
  L.yaxis = Object.assign(L.yaxis, {title: "time [s]", type: "log"});
  if (M.target) L.shapes = [{type: "line", xref: "paper", x0: 0, x1: 1, y0: M.target, y1: M.target, line: {color: css("--muted"), dash: "longdash", width: 1}}];
  if (sel != null && D.shape[sel] === o.s) { traces.push(selTrace(D.units[sel], D.t_passify[sel])); traces.push(selTrace(D.units[sel], D.t_no_passify[sel])); }
  Plotly.react(el, traces, L, {responsive: true, displaylogo: false});
  hookClick(el);
}

// ---------- Noise ----------
function noise(idx) {
  const el = document.getElementById("n-plot"), note = document.getElementById("n-note");
  const first = {};
  for (let i = 0; i < N; i++) if (D.repeats[i] === 1 && !tout(i)) {
    const k = D.dataset[i] + "|" + D.genargs[i];
    if (first[k] == null || D.n[i] < D.n[first[k]]) first[k] = i;
  }
  const pairs = idx.filter(i => D.repeats[i] > 1 && !tout(i)).map(i => [first[D.dataset[i] + "|" + D.genargs[i]], i]).filter(p => p[0] != null);
  if (!pairs.length) {
    Plotly.react(el, [], baseLayout({annotations: [{text: "no re-measured programs (needs a CSV with a repeats column, e.g. from --objective equal)", showarrow: false, xref: "paper", yref: "paper", x: .5, y: .5}]}));
    note.textContent = ""; return;
  }
  const tr = (col, name, color) => ({type: "scattergl", mode: "markers", name, x: pairs.map(p => D[col][p[0]]),
    y: pairs.map(p => D[col][p[1]]), customdata: pairs.map(p => p[1]), text: pairs.map(p => HOV[p[1]]),
    hovertemplate: "single %{x:.3f}s, median %{y:.3f}s<br>%{text}<extra></extra>", marker: {size: 6, opacity: .7, color}});
  const vals = pairs.flatMap(p => [D.t_passify[p[0]], D.t_no_passify[p[0]], D.t_passify[p[1]], D.t_no_passify[p[1]]]).filter(v => v > 0);
  const lo = Math.min(...vals) / 1.2, hi = Math.max(...vals) * 1.2;
  const L = baseLayout({shapes: [{type: "line", x0: lo, y0: lo, x1: hi, y1: hi, line: {color: css("--muted"), width: 1}}]});
  L.xaxis = Object.assign(L.xaxis, {type: "log", title: "first single run [s]"});
  L.yaxis = Object.assign(L.yaxis, {type: "log", title: "median of the re-measurement [s]", scaleanchor: "x", constrain: "domain"});
  L.xaxis.constrain = "domain";
  Plotly.react(el, [tr("t_passify", "passify", css("--pass")), tr("t_no_passify", "--no-passify", css("--nopass"))], L, {responsive: true, displaylogo: false});
  hookClick(el);
  const d = pairs.flatMap(p => ["t_passify", "t_no_passify"].map(c => Math.log2(Math.max(D[c][p[1]], M.floor) / Math.max(D[c][p[0]], M.floor))));
  const sd = Math.sqrt(d.reduce((s, v) => s + v * v, 0) / d.length);
  const dr = pairs.map(p => Math.abs(D.log2_ratio[p[1]] - D.log2_ratio[p[0]])).sort((a, b) => a - b);
  note.textContent = `${pairs.length} re-measured programs. Single run vs median: RMS difference ${fmt(sd, 3)} in log2 ` +
    `(≈ ${fmt((Math.pow(2, sd) - 1) * 100, 1)}%); the log2 ratio moved by a median of ${fmt(dr[dr.length >> 1], 3)} ` +
    `(90th percentile ${fmt(dr[Math.floor(dr.length * .9)], 3)}). Score differences below that are noise.`;
}

// ---------- Table ----------
const TCOLS = [["abs_log2_ratio", "|log2|", 2], ["t_passify", "passify s", 3], ["t_no_passify", "no-passify s", 3],
               ["repeats", "runs", 0], ["phase", "phase"], ["genargs", "branchgen args"]];
let tsort = ["abs_log2_ratio", 1];
function table(idx) {
  const [c, dir] = tsort;
  const rows = idx.slice().sort((a, b) => {
    // closeness ranking: timeouts and startup-noise programs last
    const ta = meaningful(b) - meaningful(a); if (c === "abs_log2_ratio" && ta) return ta;
    const x = D[c][a], y = D[c][b]; return (x < y ? -1 : x > y ? 1 : 0) * dir; }).slice(0, 500);
  const t = document.getElementById("t-table");
  t.innerHTML = "<thead><tr>" + TCOLS.map(([k, h]) => `<th data-k="${k}">${h}${k === c ? (dir > 0 ? " ▲" : " ▼") : ""}</th>`).join("") + "</tr></thead><tbody>" +
    rows.map(i => `<tr data-i="${i}"${i === sel ? ' class="sel"' : ""}>` + TCOLS.map(([k, , d]) => d != null
      ? `<td class="num">${fmt(D[k][i], d)}${k !== "repeats" && k !== "abs_log2_ratio" && ((k === "t_passify" && ["passify", "both"].includes(D.timeout[i])) || (k === "t_no_passify" && ["no-passify", "both"].includes(D.timeout[i]))) ? "*" : ""}</td>`
      : `<td class="${k === "genargs" ? "args" : ""}">${D[k][i]}</td>`).join("") + "</tr>").join("") + "</tbody>";
  t.querySelectorAll("th").forEach(th => th.onclick = () => { const k = th.dataset.k; tsort = [k, tsort[0] === k ? -tsort[1] : 1]; render(); });
  t.querySelectorAll("tr[data-i]").forEach(tr => tr.onclick = () => select(+tr.dataset.i));
  document.getElementById("t-info").textContent = `${Math.min(500, idx.length)} of ${idx.length} rows shown; * = timed out; click a header to sort`;
}

// ---------- details ----------
function esc(s) { return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;"); }
function select(i) {
  sel = i;
  const file = D.file[i];
  const cmds = [
    ["regenerate", `python3 branchgen.py ${D.genargs[i]} > prog.heyvl`],
    ["verify with passify", `caesar verify ${file}`],
    ["verify with --no-passify", `caesar verify ${file} --no-passify`],
  ];
  const tag = (flag) => ["both", flag].includes(D.timeout[i]) ? " (timed out)" : "";
  document.getElementById("detail").innerHTML = `<h2>Selected program</h2>
    <dl>
      <dt>passify</dt><dd>${fmt(D.t_passify[i])}s${tag("passify")} · ${esc(D.v_passify[i])}</dd>
      <dt>no-passify</dt><dd>${fmt(D.t_no_passify[i])}s${tag("no-passify")} · ${esc(D.v_no_passify[i])}</dd>
      <dt>log2 ratio</dt><dd>${fmt(D.log2_ratio[i], 3)} (${D.winner[i]} faster)</dd>
      <dt>runs/mode</dt><dd>${D.repeats[i]}${D.repeats[i] > 1 ? " (median)" : ""}</dd>
      <dt>phase</dt><dd>${esc(D.phase[i])} · #${D.n[i]} · ${esc(D.dataset[i])}</dd>
    </dl>
    <div class="note">code stats</div>
    <dl>
      <dt>assigns</dt><dd>${D.assigns[i]}${D.const_assigns && D.const_assigns[i] != null
        ? ` (const ${D.const_assigns[i]} · copy ${D.copy_assigns[i]} · expr ${D.expr_assigns[i]}, ${fmt(D.operands_per_expr[i], 1)} operands each)` : ""}</dd>
      <dt>branches</dt><dd>${D.branches[i]}${D.ifs && D.ifs[i] != null
        ? ` (if ${D.ifs[i]} · flip ${D.flips[i]} · nondet ${D.nondets[i]}, depth ${D.max_depth[i]})` : ""} · joins ${D.joins[i]}</dd>
      <dt>paths</dt><dd>2^${fmt(D.log2_paths[i], 1)}</dd>
      <dt>SSA</dt><dd>total ${D.total_ssa[i]} · max/var ${D.max_ssa_per_var[i]} (writes ${D.max_writes_per_var[i]})</dd>
    </dl>
    <div class="note">generator parameters</div>
    <pre>${esc(D.genargs[i])}</pre>` +
    cmds.map(([h, c], k) => `<div class="note">${h} <button class="btn" data-c="${k}">copy</button></div><pre>${esc(c)}</pre>`).join("") +
    `<button class="btn" id="d-shape">show its size curve</button>`;
  document.querySelectorAll("#detail [data-c]").forEach(b => b.onclick = () => {
    navigator.clipboard && navigator.clipboard.writeText(cmds[+b.dataset.c][1]).then(() => { b.textContent = "copied"; setTimeout(() => b.textContent = "copy", 1200); }, () => {}); });
  document.getElementById("d-shape").onclick = () => { showTab("Sizes"); };
  render();
}

// ---------- tabs & render ----------
const TABS = ["Parity", "Explore", "Sizes", "Noise", "Table"];
let tab = "Parity";
try { tab = localStorage.getItem("ps-tab") || tab; } catch (e) {}
if (!TABS.includes(tab)) tab = "Parity";
const nav = document.getElementById("tabs");
nav.innerHTML = TABS.map(t => `<button data-t="${t}">${t}</button>`).join("");
nav.querySelectorAll("button").forEach(b => b.onclick = () => showTab(b.dataset.t));
function showTab(t) {
  tab = t;
  try { localStorage.setItem("ps-tab", t); } catch (e) {}
  render();
}
function render() {
  nav.querySelectorAll("button").forEach(b => b.classList.toggle("on", b.dataset.t === tab));
  document.querySelectorAll(".view").forEach(v => v.style.display = v.dataset.tab === tab ? "" : "none");
  const idx = filtered();
  if (tab === "Sizes" && sel != null) {  // jump to the selected program's shape
    buildShapes(idx);
    const k = shapeList.findIndex(o => o.s === D.shape[sel]);
    if (k >= 0) shapeIdx = k;
  }
  ({Parity: parity, Explore: explore, Sizes: sizes, Noise: noise, Table: table})[tab](idx);
}
const tg = M.target ? ` · target ${M.target}s` : "";
const nt = D.timeout.filter(v => v !== "none").length;
const ne = D.abs_log2_ratio.filter((v, i) => v <= Math.log2(1.1) && meaningful(i)).length;
document.getElementById("sub").textContent =
  `${N} measurements (${uniq("dataset").join(", ")})${tg} · ${nt} with a timeout · ${ne} within 10% of equal ` +
  `runtime with the slower mode ≥ ${2 * M.floor}s`;
document.getElementById("sub").title = M.sources.join("\n");
document.querySelector('.view[data-tab="Explore"] .note').innerHTML =
  document.querySelector('.view[data-tab="Explore"] .note').innerHTML.replace("__FLOOR__", M.floor);
if (window.matchMedia) matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => render());
render();
</script>
</body>
</html>
"""

if __name__ == "__main__":
    main()
