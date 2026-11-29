#!/usr/bin/env python3
"""Update the per-task model success summary in docs/compare-runs/README.md.

Usage:
  python3 docs/compare-runs/update_model_success.py

Scans docs/compare-runs/*/results.md (1.17+) for:
- section 6: "Tehtäväkohtainen aika ja malli" (successful models per task)
- section 7: "Semanttinen tarkistus" (pytest_ok/skip/fail per task/mode)

Replaces the "## Mallien onnistuminen tehtävittäin (...)" section in README.md.
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent
README = ROOT / "README.md"
SECTION_RE = re.compile(
    r"## Mallien onnistuminen tehtävittäin \(.*?\)\n.*?(?=\n## |\Z)",
    re.S,
)


def parse_results(path: Path):
    run = path.parent.name
    text = path.read_text(encoding="utf-8")
    sem = {}
    ms = re.search(
        r"## 7\. Semanttinen tarkistus.*?\n(\| Tehtävä \| Diff \| Edit \|\n\|[-| :]+\n(?:\|[^\n]*\n)+)",
        text,
        re.S,
    )
    if ms:
        for line in ms.group(1).strip().splitlines()[2:]:
            if not line.strip().startswith("|"):
                continue
            cols = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cols) >= 3 and re.match(r"^\d", cols[0]):
                sem[cols[0]] = {"diff": cols[1], "edit": cols[2]}

    rows = []
    mt = re.search(
        r"### Tehtäväkohtainen aika ja malli\n\n(\| Tehtävä \|[^\n]*\n\|[-| :]+\n(?:\|[^\n]*\n)+)",
        text,
    )
    if not mt:
        return run, rows
    header = [c.strip() for c in mt.group(1).splitlines()[0].strip().strip("|").split("|")]
    diff_idx = edit_idx = None
    for i, h in enumerate(header):
        hl = h.lower()
        if "diff" in hl and ("malli" in hl or "model" in hl):
            diff_idx = i
        if "edit" in hl and ("malli" in hl or "model" in hl):
            edit_idx = i
    for line in mt.group(1).strip().splitlines()[2:]:
        if not line.strip().startswith("|"):
            continue
        cols = [c.strip() for c in line.strip().strip("|").split("|")]
        if not cols or not re.match(r"^\d", cols[0]):
            continue
        task = cols[0]
        for mode, idx in (("diff", diff_idx), ("edit", edit_idx)):
            if idx is None or idx >= len(cols):
                continue
            s = sem.get(task, {}).get(mode, "")
            models = [x.strip() for x in cols[idx].split(",") if x.strip() and x.strip() != "-"]
            rows.append({"run": run, "task": task, "mode": mode, "models": models, "semantic": s})
    return run, rows


def build_section(data):
    agg = defaultdict(Counter)
    total = defaultdict(Counter)
    for d in data:
        key = (d["task"], d["mode"])
        ok = "pytest_ok" in d["semantic"]
        for model in d["models"]:
            total[key][model] += 1
            if ok:
                agg[key][model] += 1
    runs = sorted({d["run"] for d in data})
    tasks = sorted({d["task"] for d in data})
    run_range = f"{runs[0]}–{runs[-1]}" if runs else "n/a"
    svg_name = f"model-success-{run_range.replace('–', '-')}.svg"
    lines = [
        f"## Mallien onnistuminen tehtävittäin ({run_range})",
        "",
        f"Lähde: compare-runien `results.md` (osiot 6 ja 7), ajot {', '.join(runs)}. "
        "Luku `ok/n` = mallin onnistuneet kutsut ajoissa, joissa tehtävä oli semanttisesti `pytest_ok` / kaikki ajot joissa malli esiintyi onnistuneena. "
        "Tämä on korrelaatio, ei kontrolloitu A/B-vertailu. Päivitä: `python3 docs/compare-runs/update_model_success.py`.",
        "",
        f"![Mallien pytest_ok-onnistuminen tehtävittäin ({run_range})]({svg_name})",
        "",
        "| Tehtävä | Diff: paras/huomio | Edit: paras/huomio |",
        "|---|---|---|",
    ]
    for task in tasks:
        short = task.split("-", 1)[1] if "-" in task else task
        cells = {}
        for mode in ("diff", "edit"):
            rows = []
            for model, c in total[(task, mode)].most_common():
                ok = agg[(task, mode)][model]
                rows.append(f"`{model}` {ok}/{c}")
            cells[mode] = ", ".join(rows[:4]) if rows else "-"
        lines.append(f"| {short} | {cells['diff']} | {cells['edit']} |")
    lines.append("")
    return "\n".join(lines)


def build_svg(data):
    agg = defaultdict(Counter)
    total = defaultdict(Counter)
    for d in data:
        key = (d["task"], d["mode"])
        ok = "pytest_ok" in d["semantic"]
        for model in d["models"]:
            total[key][model] += 1
            if ok:
                agg[key][model] += 1
    tasks = sorted({d["task"] for d in data})
    runs = sorted({d["run"] for d in data})
    run_range = f"{runs[0]}–{runs[-1]}" if runs else "n/a"
    task_labels = [t.split("-", 1)[1][:18] for t in tasks]
    models = [
        "openai/gpt-oss-120b",
        "qwen2.5-coder:14b",
        "nvidia/nemotron-3-ultra-550b-a55b:free",
        "qwen2.5-coder:7b",
        "gemma4:e4b",
    ]
    colors = {
        "openai/gpt-oss-120b": "#4C78A8",
        "qwen2.5-coder:14b": "#F58518",
        "nvidia/nemotron-3-ultra-550b-a55b:free": "#54A24B",
        "qwen2.5-coder:7b": "#E45756",
        "gemma4:e4b": "#72B7B2",
    }
    short = {
        "openai/gpt-oss-120b": "gpt-oss-120b",
        "qwen2.5-coder:14b": "qwen2.5-coder:14b",
        "nvidia/nemotron-3-ultra-550b-a55b:free": "nemotron-ultra",
        "qwen2.5-coder:7b": "qwen2.5-coder:7b",
        "gemma4:e4b": "gemma4:e4b",
    }

    def rate(task, mode, model):
        c = total[(task, mode)][model]
        ok = agg[(task, mode)][model]
        return (ok / c * 100) if c else None

    W, H = 1100, 420
    ml, mr, mt, mb = 220, 30, 50, 70
    pw, ph = W - ml - mr, H - mt - mb
    n = len(tasks)
    group_w = pw / max(n, 1)
    bar_w = group_w / (len(models) + 1)

    def svg_bar(mode, y0, title):
        parts = [f'<text x="{ml}" y="{y0-12}" font-size="14" font-family="sans-serif" font-weight="bold">{title}</text>']
        for pct in [0, 25, 50, 75, 100]:
            y = y0 + ph - (pct / 100 * ph)
            parts.append(f'<line x1="{ml}" y1="{y:.1f}" x2="{ml+pw}" y2="{y:.1f}" stroke="#ddd" />')
            parts.append(f'<text x="{ml-8}" y="{y+4:.1f}" font-size="10" text-anchor="end" font-family="sans-serif">{pct}%</text>')
        for i, task in enumerate(tasks):
            gx = ml + i * group_w
            parts.append(f'<text x="{gx+group_w/2:.1f}" y="{y0+ph+18}" font-size="9" text-anchor="middle" font-family="sans-serif">{task_labels[i]}</text>')
            for j, m in enumerate(models):
                r = rate(task, mode, m)
                x = gx + j * bar_w + 2
                if r is None:
                    parts.append(f'<rect x="{x:.1f}" y="{y0+ph-2}" width="{bar_w-3:.1f}" height="2" fill="#eee"><title>{short[m]} {task_labels[i]} {mode}: n/a</title></rect>')
                else:
                    h = r / 100 * ph
                    y = y0 + ph - h
                    parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bar_w-3:.1f}" height="{h:.1f}" fill="{colors[m]}"><title>{short[m]} {task_labels[i]} {mode}: {int(r)}%</title></rect>')
        return parts

    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H*2+40}" viewBox="0 0 {W} {H*2+40}" font-family="sans-serif">']
    parts.append('<style>text{fill:#222}</style>')
    parts.append(f'<text x="{W/2}" y="24" font-size="18" text-anchor="middle" font-weight="bold">Mallien pytest_ok-onnistuminen tehtävittäin ({run_range})</text>')
    parts += svg_bar("diff", 60, "Diff")
    parts += svg_bar("edit", H + 80, "Edit")
    lx, ly = ml, H * 2 + 20
    for i, m in enumerate(models):
        x = lx + i * 170
        parts.append(f'<rect x="{x}" y="{ly-10}" width="12" height="12" fill="{colors[m]}" />')
        parts.append(f'<text x="{x+16}" y="{ly}" font-size="11">{short[m]}</text>')
    parts.append("</svg>")
    return "\n".join(parts), run_range


def main():
    paths = sorted(ROOT.glob("1.*/results.md"))
    paths = [p for p in paths if re.search(r"/1\.(1[7-9]|2\d)/", str(p))]
    data = []
    for p in paths:
        _, rows = parse_results(p)
        data.extend(rows)
    section = build_section(data)
    readme = README.read_text(encoding="utf-8")
    if not SECTION_RE.search(readme):
        raise SystemExit("Model success section not found in README.md")
    README.write_text(SECTION_RE.sub(section, readme), encoding="utf-8")
    svg, run_range = build_svg(data)
    svg_path = ROOT / f"model-success-{run_range.replace('–', '-')}.svg"
    svg_path.write_text(svg, encoding="utf-8")
    print(f"Updated {README} and {svg_path} from {len(paths)} runs, {len(data)} rows")


if __name__ == "__main__":
    main()
