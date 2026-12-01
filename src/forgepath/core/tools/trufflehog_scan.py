from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from ..redaction import scrub_secret_text
from .exec import ExecSpec, LocalRunner

_VERSION = re.compile(r"(?:trufflehog )?v?(?P<version>[0-9]+\.[0-9]+\.[0-9]+(?:[-+][A-Za-z0-9.+-]+)?)")
_RULE_NAME = re.compile(r"[A-Za-z0-9_.-]{1,128}")
_EXCLUDED = r"(^|[\\/])(\.git|\.hg|\.svn|\.venv|venv|\.tox|\.nox|node_modules|__pycache__)([\\/]|$)"
_MAX_REPORT_CHARS = 16 * 1024 * 1024
_FINDING_EXIT = 183


def _read_findings(stdout: str, root: Path) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    for line in stdout.splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        location = row["SourceMetadata"]["Data"]["Filesystem"]
        reported = Path(location["file"])
        relative = (root / reported).relative_to(root)
        rule_name = row["DetectorName"]
        number = location.get("line", 0)
        if (
            row.get("Verified") is not False
            or not _RULE_NAME.fullmatch(rule_name)
            or not relative.parts
            or ".." in relative.parts
            or type(number) is not int
            or number < 0
        ):
            raise ValueError("Invalid TruffleHog finding metadata.")

        # Some scanners repeat a matched value in the path. Remove those values
        # before returning metadata, including arbitrary formats the redactor may miss.
        name = relative.as_posix()
        known_values = {
            value for key in ("Raw", "RawV2", "Redacted")
            if isinstance(value := row.get(key), str) and value
        }
        for value in sorted(known_values, key=lambda val: (-len(val), val)):
            name = name.replace(value, "[REDACTED]")
        findings.append({"rule_id": rule_name, "path": scrub_secret_text(name), "line": number or None})
    return findings


def _logged_scan_error(stderr: str) -> bool:
    for line in stderr.splitlines():
        if line.strip():
            event = json.loads(line)
            if event["level"].startswith(("error", "fatal", "panic")):
                return True
    return False


def run_trufflehog(repo: Path) -> dict[str, Any]:
    """Scan local regular files and export metadata only."""
    report: dict[str, Any] = {
        "scanner": "trufflehog", "scanner_version": None, "scope": "files",
        "verification": "disabled", "findings": [],
    }
    trusted_path = os.pathsep.join(path for path in os.get_exec_path() if Path(path).is_absolute())
    binary = shutil.which("trufflehog", path=trusted_path)
    if not binary:
        return dict(report, status="error", summary="Install a standalone TruffleHog binary on PATH.")
    try:
        root = repo.resolve(strict=True)
        if not root.is_dir():
            raise ValueError("Audit target must be a directory.")
        with TemporaryDirectory(prefix="forgepath-trufflehog-") as directory:
            workspace = Path(directory).resolve()
            exclude_file = workspace / "exclude.txt"
            paths = [_EXCLUDED]
            if workspace.is_relative_to(root):
                paths.append(f"^{re.escape(str(workspace))}([/\\\\]|$)")
            exclude_file.write_text("\n".join(paths) + "\n", encoding="utf-8")
            runner = LocalRunner()
            version = runner.run(ExecSpec(command=[binary, "--version"], cwd=workspace, env={}, timeout=10))
            match = _VERSION.fullmatch(version.stdout.strip())
            if not version.success or not match:
                return dict(report, status="error", summary="Could not determine the TruffleHog version.")
            report["scanner_version"] = match["version"]
            result = runner.run(ExecSpec(
                command=[
                    binary, "--json", "--no-verification", "--no-update", "--no-ignore-tag",
                    "--results=unverified", "--fail", "--fail-on-scan-errors", "--log-level=0", "--no-color",
                    "--concurrency=2", "--force-skip-binaries", "--force-skip-archives",
                    "filesystem", "--max-symlink-depth=0", "--exclude-paths", str(exclude_file),
                    str(root),
                ],
                cwd=workspace, env={}, shell=False, timeout=120, max_output_chars=_MAX_REPORT_CHARS,
            ))
        if result.timed_out:
            return dict(report, status="error", summary="TruffleHog timed out.")
        if result.blocked or result.returncode not in (0, _FINDING_EXIT):
            return dict(
                report, status="error",
                summary="TruffleHog could not complete the filesystem scan. Check that the release supports local JSON scanning.",
            )
        try:
            if _logged_scan_error(result.stderr):
                return dict(report, status="error", summary="TruffleHog reported a filesystem scan error.")
            findings = _read_findings(result.stdout, root)
        except (AttributeError, KeyError, RecursionError, TypeError, ValueError):
            return dict(report, status="error", summary="TruffleHog produced an invalid or incomplete metadata report.")
    except (OSError, RuntimeError, ValueError):
        return dict(report, status="error", summary="Could not read the audit target or prepare the TruffleHog scan.")
    if bool(findings) != (result.returncode == _FINDING_EXIT):
        return dict(report, status="error", summary="TruffleHog exit code and metadata report disagree.")
    return dict(
        report, findings=findings, status="findings" if findings else "clean",
        summary=f"TruffleHog reported {len(findings)} finding(s) in files.",
    )
