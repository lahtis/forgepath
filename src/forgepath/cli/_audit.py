from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path

from forgepath.core.config import BANDIT_SEVERITIES

from ._helpers import EXIT_AGENT, EXIT_CONFIG, EXIT_INTERRUPTED, eprint, print_json


def add_audit_parser(subparsers: argparse._SubParsersAction) -> None:
    parser = subparsers.add_parser("audit", help="Audit Python source, pinned dependencies, or secrets")
    parser.add_argument("--repo", type=Path, default=Path("."), help="Directory to scan (default: current directory)")
    parser.add_argument("--json", action="store_true", help="Print one JSON report")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--requirements", type=Path,
        help="Audit pinned requirements against PyPI (path relative to --repo, or absolute)",
    )
    mode.add_argument("--poetry-lock", type=Path, help="Audit public versions listed in a Poetry lock file")
    mode.add_argument("--secrets", action="store_true", help="Scan staged Git changes locally with Gitleaks by default")
    parser.add_argument(
        "--secret-scanner", choices=("gitleaks", "trufflehog"),
        help="With --secrets, choose Gitleaks for Git or TruffleHog for local files",
    )
    parser.add_argument("--git-history", action="store_true", help="With --secrets, scan reachable local Git history")
    parser.add_argument(
        "--min-severity", choices=BANDIT_SEVERITIES,
        help="Show findings at or above this severity",
    )
    parser.add_argument("--summary", action="store_true", help="Print counts without individual findings")
    parser.set_defaults(func=run_audit)


def run_audit(args: argparse.Namespace) -> int:
    manifest = args.requirements or args.poetry_lock
    dependency_audit = manifest is not None
    secret_scanner = args.secret_scanner or "gitleaks"
    if args.secret_scanner and not args.secrets:
        eprint("--secret-scanner requires --secrets.")
        return EXIT_CONFIG
    if args.git_history and not args.secrets:
        eprint("--git-history requires --secrets.")
        return EXIT_CONFIG
    if args.git_history and secret_scanner == "trufflehog":
        eprint("--git-history uses the Gitleaks scanner.")
        return EXIT_CONFIG
    if args.min_severity and (dependency_audit or args.secrets):
        eprint("--min-severity applies only to Bandit source audits.")
        return EXIT_CONFIG

    try:
        if dependency_audit:
            from forgepath.core.tools.dependency_audit import run_dependency_audit

            report = run_dependency_audit(args.repo, manifest, poetry=args.poetry_lock is not None)
        elif args.secrets and secret_scanner == "trufflehog":
            from forgepath.core.tools.trufflehog_scan import run_trufflehog

            report = run_trufflehog(args.repo)
        elif args.secrets:
            from forgepath.core.tools.secret_audit import run_secret_audit

            report = run_secret_audit(args.repo, history=args.git_history)
        else:
            from forgepath.core.tools.bandit_scan import run_bandit

            report = run_bandit(args.repo)
    except KeyboardInterrupt:
        report = {"status": "interrupted", "findings": [], "summary": "Audit interrupted."}
        if dependency_audit:
            report.update(scanner="pip-audit", packages=None, skipped=[])
        elif args.secrets and secret_scanner == "trufflehog":
            report.update(scanner="trufflehog", scanner_version=None, scope="files", verification="disabled")
        elif args.secrets:
            report.update(scanner="gitleaks", scanner_version=None, scope="history" if args.git_history else "staged")
        else:
            report.update(scanner="bandit", files=None)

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
                reason = f" ({package['reason']})" if package.get("reason") else ""
                eprint(f"Skipped: {package['package']}=={package['version']}{reason}")
    elif args.secrets:
        if report["scanner_version"]:
            label = "TruffleHog" if secret_scanner == "trufflehog" else "Gitleaks"
            print(f"{label} {report['scanner_version']}")
        for finding in ([] if args.summary else findings):
            commit = f" {finding['commit']}" if "commit" in finding else ""
            line = f":{finding['line']}" if finding["line"] is not None else ""
            print(f"{finding['path']!r}{line} {finding['rule_id']}{commit}")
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
