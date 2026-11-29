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
    lines = [
        f"## Mallien onnistuminen tehtävittäin ({run_range})",
        "",
        f"Lähde: compare-runien `results.md` (osiot 6 ja 7), ajot {', '.join(runs)}. "
        "Luku `ok/n` = mallin onnistuneet kutsut ajoissa, joissa tehtävä oli semanttisesti `pytest_ok` / kaikki ajot joissa malli esiintyi onnistuneena. "
        "Tämä on korrelaatio, ei kontrolloitu A/B-vertailu. Päivitä: `python3 docs/compare-runs/update_model_success.py`.",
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
    print(f"Updated {README} from {len(paths)} runs, {len(data)} rows")


if __name__ == "__main__":
    main()
