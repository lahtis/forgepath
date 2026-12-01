from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from typing import Any

from ..redaction import scrub_secret_text
from .exec import ExecSpec, LocalRunner

_MAX_REPORT_BYTES = 16 * 1024 * 1024
_FINDING_EXIT = 10
_VERSION_OUTPUT = re.compile(
    r"(?:gitleaks version )?v?(?P<version>[0-9]+\.[0-9]+\.[0-9]+"
    r"(?:-[A-Za-z0-9.-]+)?(?:\+[A-Za-z0-9.-]+)?)"
)

# Run Git against the real repository while Gitleaks sees only the private directory.
# This avoids project-provided Gitleaks ignores and disables Git diff helpers.
_GIT_WRAPPER = """#!/bin/sh
if [ "$1" = "-C" ]; then shift 2; fi
subcommand=$1
shift
case "$subcommand" in
  log) set -- --no-show-signature --no-ext-diff --no-textconv --ignore-submodules=all "$@" ;;
  diff) set -- --no-ext-diff --no-textconv --ignore-submodules=all "$@" ;;
esac
exec "$FORGEPATH_AUDIT_GIT" --no-pager -C "$FORGEPATH_AUDIT_REPO" -c core.fsmonitor=false "$subcommand" "$@"
"""

# Never write the scanner's raw Match, Secret, commit message, or offender details.
# Replace any occurrence of the detected value in the path before serializing it.
_REPORT_TEMPLATE = """[
{{- range $i, $finding := . }}
{{- if $i }},{{ end }}
{{- $path := .File }}
{{- if .Secret }}{{ $path = replace .Secret "[REDACTED]" $path }}{{ end }}
{"rule_id":{{ toJson .RuleID }},"path":{{ toJson $path }},"line":{{ .StartLine }},"commit":{{ toJson .Commit }}}
{{- end }}
]
"""


def _parse_metadata(raw: Any) -> list[dict[str, Any]]:
    if not isinstance(raw, list):
        raise ValueError("Expected a list of findings.")
    findings = []
    for row in raw:
        if not isinstance(row, dict) or set(row) != {"rule_id", "path", "line", "commit"}:
            raise ValueError("Unexpected finding metadata.")
        rule_id, name, line, commit = row["rule_id"], row["path"], row["line"], row["commit"]
        if not isinstance(rule_id, str) or not re.fullmatch(r"[a-zA-Z0-9_.-]+", rule_id):
            raise ValueError("Invalid rule ID.")
        if not isinstance(name, str) or not name or type(line) is not int or line < 1:
            raise ValueError("Invalid finding location.")
        path = PurePosixPath(name)
        if path.is_absolute() or ".." in path.parts:
            raise ValueError("Invalid finding path.")
        finding = {"rule_id": rule_id, "path": scrub_secret_text(name), "line": line}
        if commit:
            if not isinstance(commit, str) or not re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", commit):
                raise ValueError("Invalid commit ID.")
            finding["commit"] = commit
        elif commit != "":
            raise ValueError("Invalid commit ID.")
        findings.append(finding)
    return findings


def run_secret_audit(repo: Path, *, history: bool = False) -> dict[str, Any]:
    """Run a local metadata-only Gitleaks scan of staged changes or reachable commits."""
    report: dict[str, Any] = {
        "scanner": "gitleaks", "scanner_version": None,
        "scope": "history" if history else "staged", "findings": [],
    }
    trusted_path = os.pathsep.join(path for path in os.get_exec_path() if Path(path).is_absolute())
    gitleaks = shutil.which("gitleaks", path=trusted_path)
    git = shutil.which("git", path=trusted_path)
    if not gitleaks or not git or os.name != "posix":
        return dict(report, status="error", summary="Gitleaks (tested with 8.30) and Git must be on PATH on a POSIX host.")
    try:
        if Path(gitleaks).resolve().name in {"snap", "snapd"}:
            return dict(report, status="error", summary="Forgepath requires a standalone Gitleaks binary on PATH. The Snap launcher cannot use Forgepath's isolated Git runner.")
        root = repo.resolve(strict=True)
        if not root.is_dir():
            raise ValueError("Audit target must be a directory.")
        with TemporaryDirectory(prefix="forgepath-gitleaks-") as directory:
            workspace = Path(directory)
            wrapper = workspace / "git"
            wrapper.write_text(_GIT_WRAPPER, encoding="utf-8")
            wrapper.chmod(0o700)
            template = workspace / "report.tmpl"
            template.write_text(_REPORT_TEMPLATE, encoding="utf-8")
            config = workspace / "gitleaks.toml"
            config.write_text("[extend]\nuseDefault = true\n", encoding="utf-8")
            output = workspace / "report.json"
            scope = ["--log-opts=--all --full-history"] if history else ["--staged"]
            env = {
                "PATH": f"{workspace}{os.pathsep}{os.defpath}",
                "FORGEPATH_AUDIT_GIT": str(Path(git).resolve()),
                "FORGEPATH_AUDIT_REPO": str(root),
                "GIT_CONFIG_NOSYSTEM": "1",
                "GIT_CONFIG_GLOBAL": os.devnull,
                "GIT_ALLOW_PROTOCOL": "",
                "GIT_NO_LAZY_FETCH": "1",
                "GIT_TERMINAL_PROMPT": "0",
            }
            runner = LocalRunner()
            version = runner.run(ExecSpec(
                command=[gitleaks, "--version"], cwd=workspace, env=env, shell=False, timeout=10,
            ))
            match = _VERSION_OUTPUT.fullmatch(version.stdout.strip())
            if not version.success or not match:
                return dict(report, status="error", summary="Could not determine the Gitleaks version.")
            report["scanner_version"] = match["version"]

            help_result = runner.run(ExecSpec(
                command=[gitleaks, "git", "--help"], cwd=workspace, env=env, shell=False, timeout=10,
            ))
            required_flags = ("--report-template", "--log-opts" if history else "--staged")
            if not help_result.success or not all(flag in help_result.stdout for flag in required_flags):
                return dict(
                    report, status="error",
                    summary="This Gitleaks version lacks the required Git scan options. Install a release with Git scanning and custom report templates.",
                )

            check = runner.run(ExecSpec(
                command=[
                    env["FORGEPATH_AUDIT_GIT"], "-C", str(root), "rev-parse",
                    "--git-dir" if history else "--is-inside-work-tree",
                ],
                cwd=workspace, env=env, shell=False, timeout=10,
            ))
            if not check.success or (not history and check.stdout.strip() != "true"):
                return dict(report, status="error", summary="Gitleaks requires a Git repository for this scan.")

            result = runner.run(ExecSpec(
                command=[
                    gitleaks, "git", *scope, "--config", str(config),
                    "--ignore-gitleaks-allow", "--no-banner", "--redact=100", "--log-level", "error",
                    "--exit-code", str(_FINDING_EXIT), "--report-format", "template", "--report-template", str(template),
                    "--report-path", str(output), ".",
                ],
                cwd=workspace, env=env, shell=False, timeout=120,
            ))
            if result.timed_out:
                return dict(report, status="error", summary="Gitleaks timed out.")
            if result.blocked or result.returncode not in (0, _FINDING_EXIT) or result.stderr.strip() or not output.is_file():
                return dict(report, status="error", summary="Gitleaks could not complete the Git scan.")
            if output.stat().st_size > _MAX_REPORT_BYTES:
                return dict(report, status="error", summary="Gitleaks metadata report exceeds 16 MiB.")
            try:
                findings = _parse_metadata(json.loads(output.read_text(encoding="utf-8")))
            except (RecursionError, ValueError):
                return dict(report, status="error", summary="Gitleaks produced an invalid metadata report.")
    except (OSError, RuntimeError, ValueError):
        return dict(report, status="error", summary="Could not read the Git audit target or prepare the scan.")
    if bool(findings) != (result.returncode == _FINDING_EXIT):
        return dict(report, status="error", summary="Gitleaks exit code and metadata report disagree.")
    return dict(
        report, findings=findings, status="findings" if findings else "clean",
        summary=f"Gitleaks reported {len(findings)} finding(s) in {report['scope']}.",
    )
