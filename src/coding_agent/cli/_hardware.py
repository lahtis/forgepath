from __future__ import annotations

import argparse
import json

from coding_agent.core.hardware import collect_hardware_info


def add_hardware_parser(subparsers: argparse._SubParsersAction) -> None:
    p = subparsers.add_parser("hardware", help="Show detected hardware and local/cloud recommendation")
    p.add_argument("--json", action="store_true", help="Output as JSON")
    p.set_defaults(func=cmd_hardware)


def _fmt_mb(mb: int | None) -> str:
    if not isinstance(mb, int):
        return "unknown"
    gb = mb / 1024
    return f"{gb:.1f} GB ({mb} MB)"


def format_hardware_report(hw: dict) -> str:
    sysinfo = hw.get("system", {}) or {}
    cpu = hw.get("cpu", {}) or {}
    mem = hw.get("memory", {}) or {}
    gpus = hw.get("gpus", []) or []
    rec = hw.get("recommendation", {}) or {}

    lines: list[str] = []
    lines.append("Hardware")
    lines.append(f"  OS: {sysinfo.get('platform', 'unknown')} {sysinfo.get('platform_release', '')} ({sysinfo.get('machine', '')})".rstrip())
    lines.append(f"  Python: {sysinfo.get('python', 'unknown')}")
    lines.append(f"  CPU cores: logical={cpu.get('logical_cores', 'unknown')} available={cpu.get('available_cores', 'unknown')}")
    lines.append(f"  RAM: total={_fmt_mb(mem.get('total_mb'))} available={_fmt_mb(mem.get('available_mb'))}")

    lines.append("")
    lines.append("GPUs")
    if gpus:
        for g in gpus:
            name = g.get("name", "Unknown GPU")
            vendor = g.get("vendor", "Unknown")
            vram = g.get("vram_gb", 0.0)
            eff = g.get("effective_vram_gb", 0.0)
            extra = f", effective={eff:.2f} GB" if eff != vram else ""
            lines.append(f"  - {vendor} {name}: {vram:.2f} GB VRAM{extra}")
    else:
        err = hw.get("gpu_detection_error")
        if err == "not_installed":
            lines.append("  - No GPU detection (optional dependency `gpu-detector` not installed)")
        elif err == "detection_failed":
            lines.append("  - GPU detection failed")
        else:
            lines.append("  - No GPUs detected")

    lines.append("")
    lines.append("Recommendation")
    lines.append(f"  Profile: {rec.get('profile', 'unknown')}")
    if rec.get("reason"):
        lines.append(f"  Reason: {rec.get('reason')}")
    for note in rec.get("notes", []) or []:
        lines.append(f"  - {note}")
    return "\n".join(lines)


def cmd_hardware(args: argparse.Namespace) -> int:
    hw = collect_hardware_info()
    if getattr(args, "json", False):
        print(json.dumps(hw, ensure_ascii=False, indent=2))
    else:
        print(format_hardware_report(hw))
    return 0
