from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path

from forgepath.core.config import BANDIT_SEVERITIES

from ._helpers import EXIT_AGENT, EXIT_CONFIG, EXIT_INTERRUPTED, eprint, print_json


def add_audit_parser(subparsers: argparse._SubParsersAction) -> None:
    parser = subparsers.add_parser("audit", help="Audit Python source or pinned dependencies")
    parser.add_argument("--repo", type=Path, default=Path("."), help="Directory to scan (default: current directory)")
    parser.add_argument("--json", action="store_true", help="Print one JSON report")
    parser.add_argument(
        "--requirements", type=Path,
        help="Audit pinned requirements against PyPI (path relative to --repo, or absolute)",
    )
    parser.add_argument(
        "--min-severity", choices=BANDIT_SEVERITIES,
        help="Show findings at or above this severity",
    )
    parser.add_argument("--summary", action="store_true", help="Print counts without individual findings")
    parser.set_defaults(func=run_audit)


def run_audit(args: argparse.Namespace) -> int:
    dependency_audit = args.requirements is not None
    try:
        if dependency_audit:
            if args.min_severity:
                eprint("--min-severity applies only to Bandit source audits.")
                return EXIT_CONFIG
            from forgepath.core.tools.dependency_audit import run_dependency_audit

            report = run_dependency_audit(args.repo, args.requirements)
        else:
            from forgepath.core.tools.bandit_scan import run_bandit

            report = run_bandit(args.repo)
    except KeyboardInterrupt:
        report = {
            "scanner": "pip-audit" if dependency_audit else "bandit", "status": "interrupted",
            "findings": [], "summary": "Audit interrupted.",
        }
        report.update({"packages": None, "skipped": []} if dependency_audit else {"files": None})

    findings = report["findings"]
    if args.min_severity and report["status"] in {"clean", "findings"}:
        severities = BANDIT_SEVERITIES[BANDIT_SEVERITIES.index(args.min_severity):]
        findings = [finding for finding in findings if finding["severity"] in severities]
        report = dict(
            report,
            findings=findings,
            status="findings" if findings else "clean",
            summary=f"Bandit reported {len(findings)} finding(s) at {args.min_severity} severity or higher.",
        )

    if args.json:
        print_json(report, indent=None)
    elif dependency_audit:
        if not args.summary:
            for finding in findings:
                fixes = ", ".join(finding["fix_versions"]) or "none listed"
                print(f"{finding['package']}=={finding['version']} {finding['id']}  Fixed versions: {fixes}")
            for package in report["skipped"]:
                eprint(f"Skipped: {package['package']}=={package['version']}")
    else:
        for finding in ([] if args.summary else findings):
            print(
                f"{finding['path']!r}:{finding['line']} {finding['rule_id']!r} "
                f"[{finding['severity']}, {finding['confidence']} confidence] {finding['rule_name']!r}"
            )
        if findings:
            for label, groups in (
                ("Severity", (row["severity"] for row in findings)),
                ("Rule", (row["rule_id"] for row in findings)),
                ("Directory", (str(Path(row["path"]).parent) for row in findings)),
            ):
                counts = Counter(groups)
                print(f"{label}: " + ", ".join(f"{key!r}={count}" for key, count in counts.most_common()))

    if not args.json:
        if report["status"] in {"error", "interrupted"}:
            eprint(report["summary"])
        else:
            print(report["summary"])

    return {
        "clean": 0, "no_files": 0, "no_dependencies": 0, "findings": 1,
        "error": EXIT_AGENT, "interrupted": EXIT_INTERRUPTED,
    }[report["status"]]
