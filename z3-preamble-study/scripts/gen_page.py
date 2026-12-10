"""Build the report page from the experiment CSVs.

usage: gen_page.py OUT.html
Reads the host CSV, the e2e CSVs and the SMT-level CSVs from fixed paths.
"""

import csv
import html
import re
import statistics as st
import sys
from collections import defaultdict

S = "/tmp/claude-1000/-work/563900d9-17c6-42a8-a4b1-03812d513bd4/scratchpad"
HOST = "/work/runs-20261208-152829/passify-bench.csv"
Rows = list[dict[str, str]]

GROUP_A = [
    "brp_4",
    "brp_6",
    "grid_cond_wlp_3",
    "grid_cond_wlp_4",
    "grid_cond_wp_4",
    "irwin_hall10",
    "irwin_hall16",
    "plane_5",
    "rabin_1",
    "refute_brp_cond_wlp_5",
    "refute_brp_cond_wlp_10",
    "tortoise_hare8",
    "uniform_grid_walk_2",
    "uniform_grid_walk_cond_wlp_2",
    "uniform_grid_walk_cond_wlp_3",
]
GROUP_C = [
    "coupon_collector_4_u4",
    "nondet_brp_6",
    "lshift_10",
    "nondet_geo_grid_3",
    "rshift_8",
    "multiply",
]
GROUP_B = [
    "brp_8",
    "geo_grid_2",
    "grid_3",
    "grid_cond_wlp_6",
    "grid_cond_wp_6",
    "lossy_sum_5",
    "monte_carlo_pi4",
    "plane_10",
    "plane_20",
    "rabin_2",
    "uniform_grid_walk_3",
    "uniform_grid_walk_cond_wp_2",
]
E2E_VARIANTS = ["base", "emulated", "pre_se", "pre_full", "pre_full_c"]


def stem(path: str) -> str:
    return path.split("/")[-1].rsplit(".", 1)[0]


def base_mode(mode: str) -> str:
    return re.sub(r"\s*--z3-seed \d+", "", mode).strip() or "passify"


class Stat:
    def __init__(self, n: int, times: list[float], other: list[str]) -> None:
        self.n = n
        self.times = times
        self.other = other

    @property
    def solved(self) -> int:
        return len(self.times)

    @property
    def med(self) -> float | None:
        return st.median(self.times) if self.times else None


def e2e_stat(rs: Rows) -> Stat:
    ok = [
        float(r["wall_s"])
        for r in rs
        if r["status"] in ("pass", "fail") and r["ok"] == "1"
    ]
    other = sorted(
        {
            r["status"]
            for r in rs
            if not (r["status"] in ("pass", "fail") and r["ok"] == "1")
        }
        - {"timeout"}
    )
    return Stat(len(rs), ok, other)


def smt_stat(rs: Rows) -> Stat:
    ok = [float(r["wall_s"]) for r in rs if r["result"] in ("sat", "unsat")]
    return Stat(len(rs), ok, [])


def fmt(s: Stat | None) -> str:
    if s is None or s.n == 0:
        return '<span class="na">–</span>'
    frac = f'<span class="frac">{s.solved}/{s.n}</span>'
    if not s.times:
        return frac
    return f'{frac} <span class="med">{s.med:.1f}</span><span class="max">/{max(s.times):.1f}</span>'


def verdict(s: Stat, ref: Stat) -> str:
    """Classify a cell against the reference cell: better, worse or same."""
    if s.n == 0 or ref.n == 0:
        return ""
    rs, rr = s.solved / s.n, ref.solved / ref.n
    if rs > rr + 0.15:
        return "better"
    if rs < rr - 0.15:
        return "worse"
    if s.med is None or ref.med is None:
        return ""
    if abs(s.med - ref.med) < 0.3:
        return ""
    if s.med < ref.med / 1.5:
        return "better"
    if s.med > ref.med * 1.5:
        return "worse"
    return ""


def load_e2e() -> tuple[dict[tuple[str, str], Stat], dict[tuple[str, str], Stat]]:
    host: dict[tuple[str, str], Rows] = defaultdict(list)
    for r in csv.DictReader(open(HOST)):
        host[(stem(r["file"]), base_mode(r["mode"]))].append(r)
    local: dict[tuple[str, str], Rows] = defaultdict(list)
    for g in "ABC":
        for r in csv.DictReader(open(f"{S}/e2e-{g}/all.csv")):
            local[(stem(r["file"]), r["variant"])].append(r)
        for r in csv.DictReader(open(f"{S}/e2e-{g}2/all.csv")):
            local[(stem(r["file"]), "pre_full_c")].append(r)
    return (
        {k: e2e_stat(v) for k, v in host.items()},
        {k: e2e_stat(v) for k, v in local.items()},
    )


def e2e_table(
    files: list[str],
    host: dict[tuple[str, str], Stat],
    local: dict[tuple[str, str], Stat],
) -> str:
    head = (
        "<tr><th>file</th><th>host<br>passify</th><th>host<br>no-passify</th>"
        + "".join(f"<th>{v}</th>" for v in E2E_VARIANTS)
        + "</tr>"
    )
    body = []
    for f in files:
        ref = local[(f, "base")]
        cells = [
            f'<td class="h">{fmt(host.get((f, "passify")))}</td>',
            f'<td class="h">{fmt(host.get((f, "--no-passify")))}</td>',
        ]
        for v in E2E_VARIANTS:
            s = local[(f, v)]
            cls = "" if v == "base" else verdict(s, ref)
            extra = f' <span class="err">{",".join(s.other)}</span>' if s.other else ""
            cells.append(f'<td class="{cls}">{fmt(s)}{extra}</td>')
        body.append(f'<tr><th scope="row">{html.escape(f)}</th>{"".join(cells)}</tr>')
    return f'<div class="tw"><table class="res"><thead>{head}</thead><tbody>{"".join(body)}</tbody></table></div>'


def smt_table(path: str, variants: list[str], ref: str, labels: dict[str, str]) -> str:
    d: dict[tuple[str, str], Rows] = defaultdict(list)
    for r in csv.DictReader(open(path)):
        d[(r["dump"].split(".")[0], r["variant"])].append(r)
    files = sorted({f for f, _ in d})
    head = (
        "<tr><th>query</th>"
        + "".join(f"<th>{labels.get(v, v)}</th>" for v in variants)
        + "</tr>"
    )
    body = []
    for f in files:
        refs = smt_stat(d[(f, ref)])
        cells = []
        for v in variants:
            s = smt_stat(d[(f, v)])
            cls = "" if v == ref else verdict(s, refs)
            cells.append(f'<td class="{cls}">{fmt(s)}</td>')
        body.append(f'<tr><th scope="row">{html.escape(f)}</th>{"".join(cells)}</tr>')
    return f'<div class="tw"><table class="res"><thead>{head}</thead><tbody>{"".join(body)}</tbody></table></div>'


def main() -> None:
    host, local = load_e2e()
    tmpl = open(f"{S}/page_template.html").read()
    page = (
        tmpl.replace("{{E2E_A}}", e2e_table(GROUP_A, host, local))
        .replace("{{E2E_C}}", e2e_table(GROUP_C, host, local))
        .replace("{{E2E_B}}", e2e_table(GROUP_B, host, local))
        .replace(
            "{{SMT10}}",
            smt_table(
                f"{S}/sweep10/all.csv",
                ["inc", "noninc", "smt_tactic", "preamble_smt"],
                "inc",
                {
                    "inc": "incremental<br>(Caesar's path)",
                    "noninc": "non-incremental<br>(solver 1)",
                    "smt_tactic": "smt core,<br>no preamble",
                    "preamble_smt": "preamble<br>+ smt core",
                },
            ),
        )
        .replace(
            "{{ABL}}",
            smt_table(
                f"{S}/ablation/all.csv",
                [
                    "pre_full",
                    "only_ctx",
                    "drop_ctx",
                    "only_se",
                    "drop_se",
                    "only_eu",
                    "drop_eu",
                ],
                "pre_full",
                {"pre_full": "full<br>preamble"},
            ),
        )
    )
    assert "{{" not in page
    with open(sys.argv[1], "w") as fh:
        fh.write(page)


main()
