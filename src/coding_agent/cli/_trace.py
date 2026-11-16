from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from coding_agent.core.trace_report import aggregate_trace, format_trace_report

from ._helpers import EXIT_CONFIG


def add_trace_parser(subparsers: argparse._SubParsersAction) -> None:
    p_trace = subparsers.add_parser("trace", help="Inspect trace files")
    sub = p_trace.add_subparsers(dest="trace_command", required=True)

    p_report = sub.add_parser("report", help="Summarize a JSONL trace file (calls, latency, TTFT, tokens, selection paths)")
    p_report.add_argument("path", type=str, help="Path to trace JSONL file")
    p_report.add_argument("--json", action="store_true", help="Output report as JSON")
    p_report.set_defaults(func=cmd_report)


def cmd_report(args: argparse.Namespace) -> int:
    path = Path(args.path)
    if not path.exists():
        print(f"error: trace file not found: {path}", file=sys.stderr)
        return EXIT_CONFIG
    try:
        report = aggregate_trace(path)
    except Exception as e:
        print(f"error: failed to read trace report {path}: {e}", file=sys.stderr)
        return EXIT_CONFIG
    if getattr(args, "json", False):
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(format_trace_report(report))
    return 0
