#!/usr/bin/env python3
"""Update the per-task model success summary in docs/compare-runs/README.md.

Usage:
  python3 docs/compare-runs/update_model_success.py

Scans docs/compare-runs/*/results.md for:
- section 6: "Tehtäväkohtainen aika ja malli" (successful models per task)
- section 7: "Semanttinen tarkistus" (pytest_ok/skip/fail per task/mode)

Optionally enriches model->provider mapping from local trace*.jsonl files
(gitignored raw artifacts may still exist on disk).

Replaces the "## Mallien onnistuminen tehtävittäin (...)" section in README.md
and regenerates SVG bar charts. Model/run selection is data-driven.
"""
from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent
README = ROOT / "README.md"
SECTION_RE = re.compile(
    r"## Mallien onnistuminen tehtävittäin \(.*?\)\n.*?(?=\n## |\Z)",
    re.S,
)

PALETTE = [
    "#4C78A8", "#F58518", "#54A24B", "#E45756", "#72B7B2",
    "#EECA3B", "#B279A2", "#FF9DA6", "#9D755D", "#BAB0AC",
]
FAIL_COLOR = "#d73027"
SKIP_COLOR = "#bbbbbb"

LOCAL_PROVIDERS = {
    "ollama", "ollama-2", "llama.cpp", "llamacpp", "localai", "vllm", "sglang", "lmstudio",
}


def _is_local(provider: str, model: str = "") -> bool:
    p = (provider or "").lower()
    m = (model or "").lower()
    if p in LOCAL_PROVIDERS:
        return True
    if any(x in p for x in ("ollama", "llama.cpp", "localai", "vllm", "sglang", "lmstudio")):
        return True
    # Heuristic when provider unknown: ollama-style tags usually have ':' and no org prefix.
    if not p and ":" in m and "/" not in m:
        return True
    return False


def _short_model(name: str) -> str:
    s = name.split("/")[-1]
    return s if len(s) <= 24 else s[:21] + "..."


def _model_colors(models: list[str]) -> dict[str, str]:
    return {m: PALETTE[i % len(PALETTE)] for i, m in enumerate(models)}


def _semantic_kind(semantic: str) -> str:
    s = (semantic or "").strip().lower()
    if "pytest_ok" in s:
        return "ok"
    if "pytest_fail" in s or s == "fail":
        return "fail"
    if "skip" in s or "no_run" in s or "providers_unavailable" in s or not s or s == "-":
        return "skip"
    return "fail"


def _parse_trace_providers(run_dir: Path) -> dict[tuple[str, str, str], str]:
    """Map (task, mode, model) -> provider from local trace jsonl files."""
    out: dict[tuple[str, str, str], str] = {}
    for trace in run_dir.glob("*/trace-*.jsonl"):
        mode = trace.parent.name  # diff/edit
        name = trace.name
        m = re.match(r"trace-\d+-(.+)\.jsonl$", name)
        if not m:
            continue
        task = m.group(1)
        # normalize task slug to match results.md task column by prefix match later; keep full
        try:
            with trace.open(encoding="utf-8", errors="replace") as f:
                for line in f:
                    line = line.strip()
                    if not line or '"provider"' not in line or '"model"' not in line:
                        continue
                    try:
                        obj = json.loads(line)
                    except Exception:
                        continue
                    provider = obj.get("provider")
                    model = obj.get("model")
                    if isinstance(provider, str) and isinstance(model, str) and provider and model:
                        out[(task, mode, model)] = provider
        except Exception:
            continue
    return out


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

    trace_providers = _parse_trace_providers(path.parent)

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
            providers = {}
            for model in models:
                # trace filenames contain slug without leading NN-? in our matcher we kept full suffix after NN-
                task_slug = task.split("-", 1)[1] if "-" in task else task
                prov = trace_providers.get((task_slug, mode, model))
                if not prov:
                    # try exact task key as stored
                    prov = trace_providers.get((task, mode, model))
                providers[model] = prov or ""
            rows.append({"run": run, "task": task, "mode": mode, "models": models, "semantic": s, "providers": providers})
    return run, rows


def _collect_stats(data):
    # key: (scope, task, mode, model) -> Counter(ok/fail/skip)
    stats = defaultdict(lambda: Counter(ok=0, fail=0, skip=0, n=0))
    providers = {}
    for d in data:
        kind = _semantic_kind(d["semantic"])
        for model in d["models"]:
            prov = (d.get("providers") or {}).get(model, "")
            if prov:
                providers[model] = prov
            scope = "local" if _is_local(providers.get(model, ""), model) else "cloud"
            key = (scope, d["task"], d["mode"], model)
            stats[key][kind] += 1
            stats[key]["n"] += 1
    return stats, providers


def _top_models(stats, scope: str, limit: int = 8) -> list[str]:
    counts = Counter()
    for (sc, _task, _mode, model), c in stats.items():
        if sc == scope:
            counts[model] += c["n"]
    return [m for m, _ in counts.most_common(limit)]


def _rate(c):
    return (c["ok"] / c["n"]) if c["n"] else 0.0


def _fmt_model(model, c):
    return f"`{_short_model(model)}` {c['ok']}/{c['n']} (f={c['fail']},s={c['skip']})"


def _format_cell(stats, scope, task, mode) -> str:
    rows = []
    for (sc, t, md, model), c in stats.items():
        if sc != scope or t != task or md != mode:
            continue
        rows.append((model, c))
    if not rows:
        return "-"
    rows.sort(key=lambda x: (-_rate(x[1]), -x[1]["n"], x[0]))
    best_model, best_c = rows[0]
    worst_model, worst_c = rows[-1]
    best = _fmt_model(best_model, best_c)
    if len(rows) == 1:
        return f"paras: {best}"
    worst = _fmt_model(worst_model, worst_c)
    if best_model == worst_model:
        return f"paras: {best}"
    return f"paras: {best} · heikoin: {worst}"


def _build_scope_section(stats, scope: str, tasks: list[str], run_range: str, runs: list[str], svg_name: str, pie_name: str) -> list[str]:
    title = "Paikalliset mallit" if scope == "local" else "Pilvimallit"
    lines = [
        f"### {title}",
        "",
        f"![{title} pytest_ok-onnistuminen tehtävittäin ({run_range})]({svg_name})",
        "",
        f"![{title} kokonaistulos ({run_range})]({pie_name})",
        "",
        "| Tehtävä | Diff: paras / heikoin | Edit: paras / heikoin |",
        "|---|---|---|",
    ]
    for task in tasks:
        short = task.split("-", 1)[1] if "-" in task else task
        diff = _format_cell(stats, scope, task, "diff")
        edit = _format_cell(stats, scope, task, "edit")
        lines.append(f"| {short} | {diff} | {edit} |")
    lines.append("")
    return lines


def build_section(data):
    stats, _providers = _collect_stats(data)
    runs = sorted({d["run"] for d in data})
    tasks = sorted({d["task"] for d in data})
    run_range = f"{runs[0]}–{runs[-1]}" if runs else "n/a"
    local_svg = f"model-success-local-{run_range.replace('–', '-')}.svg"
    cloud_svg = f"model-success-cloud-{run_range.replace('–', '-')}.svg"
    local_pie = f"model-success-local-pie-{run_range.replace('–', '-')}.svg"
    cloud_pie = f"model-success-cloud-pie-{run_range.replace('–', '-')}.svg"

    lines = [
        f"## Mallien onnistuminen tehtävittäin ({run_range})",
        "",
        f"Lähde: compare-runien `results.md` (osiot 6 ja 7), ajot {', '.join(runs)}. "
        "Luku `ok/n (f=fail,s=skip)` = tehtävät, joissa malli esiintyi osion 6 onnistuneiden mallien joukossa: "
        "`ok` = semanttinen `pytest_ok`, `f` = semanttinen `pytest_fail`, `s` = `skip/no_run/providers_unavailable`. "
        "Epäonnistumiset ovat mukana nimittäjässä ja eriteltyinä. Tämä ei laske mallikutsuja, jotka epäonnistuivat ennen kuin malli pääsi osion 6 onnistuneiden listalle; "
        "paikalliset trace-tiedostot voivat sisältää tarkemman kutsutason virhedatan. "
        "Tämä on korrelaatio, ei kontrolloitu A/B-vertailu. Päivitä: `python3 docs/compare-runs/update_model_success.py`.",
        "",
    ]
    lines += _build_scope_section(stats, "cloud", tasks, run_range, runs, cloud_svg, cloud_pie)
    lines += _build_scope_section(stats, "local", tasks, run_range, runs, local_svg, local_pie)
    return "\n".join(lines)


def _build_scope_svg(data, scope: str):
    stats, _ = _collect_stats(data)
    tasks = sorted({d["task"] for d in data})
    runs = sorted({d["run"] for d in data})
    run_range = f"{runs[0]}–{runs[-1]}" if runs else "n/a"
    task_labels = [t.split("-", 1)[1][:18] for t in tasks]
    models = _top_models(stats, scope)
    if not models:
        # empty placeholder
        svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="800" height="80"><text x="20" y="40" font-family="sans-serif" font-size="14">Ei {scope}-mallidataa</text></svg>'
        return svg, run_range
    colors = _model_colors(models)
    short = {m: _short_model(m) for m in models}

    def counts(task, mode, model):
        c = stats.get((scope, task, mode, model))
        if not c or c["n"] == 0:
            return None
        return c

    W, H = 1160, 420
    ml, mr, mt, mb = 220, 30, 50, 80
    pw, ph = W - ml - mr, H - mt - mb
    n_tasks = len(tasks)
    group_w = pw / max(n_tasks, 1)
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
                c = counts(task, mode, m)
                x = gx + j * bar_w + 2
                bw = bar_w - 3
                if c is None:
                    parts.append(f'<rect x="{x:.1f}" y="{y0+ph-2}" width="{bw:.1f}" height="2" fill="#eee"><title>{short[m]} {task_labels[i]} {mode}: n/a</title></rect>')
                    continue
                total = c["n"]
                # stacked: ok (model color), fail (red), skip (gray)
                ok_h = (c["ok"] / total) * ph
                fail_h = (c["fail"] / total) * ph
                skip_h = (c["skip"] / total) * ph
                y = y0 + ph
                # draw from bottom up: skip, fail, ok
                segments = [
                    (skip_h, SKIP_COLOR, "skip"),
                    (fail_h, FAIL_COLOR, "fail"),
                    (ok_h, colors[m], "ok"),
                ]
                title_txt = f"{short[m]} {task_labels[i]} {mode}: ok={c['ok']} fail={c['fail']} skip={c['skip']} n={total}"
                for h, color, _label in segments:
                    if h <= 0:
                        continue
                    y -= h
                    parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bw:.1f}" height="{h:.1f}" fill="{color}"><title>{title_txt}</title></rect>')
        return parts

    scope_title = "Paikalliset mallit" if scope == "local" else "Pilvimallit"
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H*2+60}" viewBox="0 0 {W} {H*2+60}" font-family="sans-serif">']
    parts.append('<style>text{fill:#222}</style>')
    parts.append(f'<text x="{W/2}" y="24" font-size="18" text-anchor="middle" font-weight="bold">{scope_title}: pytest_ok/fail/skip tehtävittäin ({run_range})</text>')
    parts += svg_bar("diff", 60, "Diff")
    parts += svg_bar("edit", H + 80, "Edit")
    # legend: models + outcome colors
    lx, ly = ml, H * 2 + 20
    for i, m in enumerate(models):
        x = lx + (i % 5) * 170
        yy = ly + (i // 5) * 18
        parts.append(f'<rect x="{x}" y="{yy-10}" width="12" height="12" fill="{colors[m]}" />')
        parts.append(f'<text x="{x+16}" y="{yy}" font-size="11">{short[m]} (ok)</text>')
    # outcome legend
    oy = ly + ((len(models) - 1) // 5 + 1) * 18 + 6
    parts.append(f'<rect x="{ml}" y="{oy-10}" width="12" height="12" fill="{FAIL_COLOR}" />')
    parts.append(f'<text x="{ml+16}" y="{oy}" font-size="11">fail (pytest_fail)</text>')
    parts.append(f'<rect x="{ml+170}" y="{oy-10}" width="12" height="12" fill="{SKIP_COLOR}" />')
    parts.append(f'<text x="{ml+186}" y="{oy}" font-size="11">skip/no_run/unavailable</text>')
    parts.append("</svg>")
    return "\n".join(parts), run_range


def _build_pie_svg(data, scope: str):
    import math
    stats, _ = _collect_stats(data)
    runs = sorted({d["run"] for d in data})
    run_range = f"{runs[0]}–{runs[-1]}" if runs else "n/a"
    totals = Counter(ok=0, fail=0, skip=0)
    for (sc, _task, _mode, _model), c in stats.items():
        if sc != scope:
            continue
        for k in ("ok", "fail", "skip"):
            totals[k] += c[k]
    total = sum(totals.values())
    scope_title = "Paikalliset mallit" if scope == "local" else "Pilvimallit"
    W, H = 520, 260
    cx, cy, r = 130, 140, 90
    colors = [("#54A24B", "ok", totals["ok"]), (FAIL_COLOR, "fail", totals["fail"]), (SKIP_COLOR, "skip", totals["skip"])]
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" font-family="sans-serif">']
    parts.append('<style>text{fill:#222}</style>')
    parts.append(f'<text x="{W/2}" y="24" font-size="15" text-anchor="middle" font-weight="bold">{scope_title}: kokonaistulos ({run_range})</text>')
    if total == 0:
        parts.append(f'<text x="{W/2}" y="{H/2}" font-size="14" text-anchor="middle">Ei dataa</text></svg>')
        return "\n".join(parts), run_range
    start = -math.pi / 2
    for color, label, value in colors:
        if value <= 0:
            continue
        angle = 2 * math.pi * (value / total)
        end = start + angle
        x1 = cx + r * math.cos(start)
        y1 = cy + r * math.sin(start)
        x2 = cx + r * math.cos(end)
        y2 = cy + r * math.sin(end)
        large = 1 if angle > math.pi else 0
        if value == total:
            parts.append(f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{color}"><title>{label}: {value}/{total} ({value*100/total:.1f}%)</title></circle>')
        else:
            d = f"M {cx:.2f} {cy:.2f} L {x1:.2f} {y1:.2f} A {r} {r} 0 {large} 1 {x2:.2f} {y2:.2f} Z"
            parts.append(f'<path d="{d}" fill="{color}" stroke="#fff" stroke-width="1"><title>{label}: {value}/{total} ({value*100/total:.1f}%)</title></path>')
        start = end
    lx, ly = 270, 90
    for i, (color, label, value) in enumerate(colors):
        y = ly + i * 28
        pct = (value * 100 / total) if total else 0
        parts.append(f'<rect x="{lx}" y="{y-12}" width="14" height="14" fill="{color}" />')
        parts.append(f'<text x="{lx+20}" y="{y}" font-size="13">{label}: {value} ({pct:.1f}%)</text>')
    parts.append(f'<text x="{lx}" y="{ly+96}" font-size="12" fill="#555">Yhteensä: {total}</text>')
    parts.append('</svg>')
    return "\n".join(parts), run_range


def main():
    paths = sorted(ROOT.glob("1.*/results.md"))
    data = []
    used_paths = []
    for p in paths:
        text = p.read_text(encoding="utf-8")
        if "### Tehtäväkohtainen aika ja malli" not in text or "## 7. Semanttinen tarkistus" not in text:
            continue
        _, rows = parse_results(p)
        if rows:
            data.extend(rows)
            used_paths.append(p)
    section = build_section(data)
    readme = README.read_text(encoding="utf-8")
    if not SECTION_RE.search(readme):
        raise SystemExit("Model success section not found in README.md")
    README.write_text(SECTION_RE.sub(section, readme), encoding="utf-8")

    runs = sorted({d["run"] for d in data})
    run_range = f"{runs[0]}–{runs[-1]}" if runs else "n/a"
    for scope in ("cloud", "local"):
        svg, _ = _build_scope_svg(data, scope)
        svg_path = ROOT / f"model-success-{scope}-{run_range.replace('–', '-')}.svg"
        svg_path.write_text(svg, encoding="utf-8")
        print(f"Wrote {svg_path}")
        pie, _ = _build_pie_svg(data, scope)
        pie_path = ROOT / f"model-success-{scope}-pie-{run_range.replace('–', '-')}.svg"
        pie_path.write_text(pie, encoding="utf-8")
        print(f"Wrote {pie_path}")

    # Remove old single-chart file if present
    old = ROOT / f"model-success-{run_range.replace('–', '-')}.svg"
    if old.exists():
        old.unlink()
        print(f"Removed old {old}")

    print(f"Updated {README} from {len(used_paths)} runs, {len(data)} rows")


if __name__ == "__main__":
    main()
