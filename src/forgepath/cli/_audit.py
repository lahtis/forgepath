from __future__ import annotations

import argparse
from pathlib import Path

from ._helpers import EXIT_AGENT, EXIT_INTERRUPTED, eprint, print_json


def add_audit_parser(subparsers: argparse._SubParsersAction) -> None:
    parser = subparsers.add_parser("audit", help="Scan Python source locally with Bandit")
    parser.add_argument("--repo", type=Path, default=Path("."), help="Directory to scan (default: current directory)")
    parser.add_argument("--json", action="store_true", help="Print one JSON report")
    parser.set_defaults(func=run_audit)


def run_audit(args: argparse.Namespace) -> int:
    from forgepath.core.tools.bandit_scan import run_bandit

    try:
        report = run_bandit(args.repo)
    except KeyboardInterrupt:
        report = {
            "scanner": "bandit", "status": "interrupted", "files": None,
            "findings": [], "summary": "Audit interrupted.",
        }

    if args.json:
        print_json(report, indent=None)
    else:
        for finding in report["findings"]:
            print(
                f"{finding['path']!r}:{finding['line']} {finding['rule_id']!r} "
                f"[{finding['severity']}, {finding['confidence']} confidence] {finding['rule_name']!r}"
            )
        if report["status"] in {"error", "interrupted"}:
            eprint(report["summary"])
        else:
            print(report["summary"])

    return {"clean": 0, "no_files": 0, "findings": 1, "error": EXIT_AGENT, "interrupted": EXIT_INTERRUPTED}[report["status"]]
