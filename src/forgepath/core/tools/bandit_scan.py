from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import sys
import tokenize
from collections import Counter
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from ..config import BANDIT_SEVERITIES
from ..redaction import scrub_secret_text
from .exec import ExecSpec, LocalRunner

_EXCLUDED_DIRECTORIES = {".git", ".hg", ".svn", ".venv", "venv", ".tox", ".nox", "__pycache__", "node_modules"}
_MAX_REPORT_BYTES = 16 * 1024 * 1024


def _raise_walk_error(error: OSError) -> None:
    raise error


def _copy_python_files(root: Path, snapshot: Path) -> int:
    count = 0
    for directory, subdirs, names in os.walk(root, onerror=_raise_walk_error):
        folder = Path(directory)
        subdirs[:] = sorted(
            name for name in subdirs
            if name not in _EXCLUDED_DIRECTORIES
            and folder / name != snapshot.parent
            and not (folder / name).is_symlink()
        )
        for name in sorted(names):
            source = folder / name
            if source.suffix != ".py" or not stat.S_ISREG(source.lstat().st_mode):
                continue
            if not source.resolve(strict=True).is_relative_to(root):
                raise ValueError("A source path escaped the audit directory.")
            target = snapshot / source.relative_to(root)
            target.parent.mkdir(parents=True, exist_ok=True)
            flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
            with os.fdopen(os.open(source, flags), "rb") as src:
                if not stat.S_ISREG(os.fstat(src.fileno()).st_mode):
                    raise ValueError("A source path changed during the audit.")
                with target.open("wb") as dst:
                    shutil.copyfileobj(src, dst)
            count += 1
    return count


def _source_lines(path: Path) -> list[str]:
    with tokenize.open(path) as source:
        return source.readlines()


def _normalize_finding(
    row: dict[str, Any], snapshot: Path, *,
    fingerprint_severities: tuple[str, ...], source_lines: Callable[[Path], list[str]],
) -> dict[str, Any]:
    path = Path(row["filename"])
    if path.is_absolute():
        path = path.relative_to(snapshot)
    else:
        path = path.relative_to("source")
    if ".." in path.parts or path.suffix != ".py" or not (snapshot / path).is_file():
        raise ValueError("Unexpected Bandit finding path.")
    line = row["line_number"]
    severity, confidence = row["issue_severity"], row["issue_confidence"]
    if type(line) is not int or line < 1:
        raise ValueError("Invalid Bandit finding line.")
    if severity not in ("LOW", "MEDIUM", "HIGH", "UNDEFINED") or confidence not in (
        "LOW", "MEDIUM", "HIGH", "UNDEFINED",
    ):
        raise ValueError("Invalid Bandit finding rating.")
    rule_id, rule_name = row["test_id"], row["test_name"]
    if not all(isinstance(value, str) and value for value in (rule_id, rule_name)):
        raise ValueError("Invalid Bandit finding metadata.")
    finding = {
        "rule_id": scrub_secret_text(rule_id),
        "rule_name": scrub_secret_text(rule_name),
        "path": scrub_secret_text(path.as_posix()),
        "line": line,
        "severity": severity.lower(),
        "confidence": confidence.lower(),
    }
    if severity.lower() in fingerprint_severities:
        lines = source_lines(snapshot / path)
        affected = row["line_range"] or [line]
        context = [lines[index - 1].strip() for index in affected]
        # Keep raw paths and source text out of exported findings and tester feedback.
        identity = json.dumps([path.as_posix(), rule_id, row["issue_text"], context])
        finding["_fingerprint"] = hashlib.sha256(identity.encode()).hexdigest()
    return finding



def run_bandit(path: Path, *, fingerprint_min_severity: str | None = None) -> dict[str, Any]:
    """Scan a directory for Python security findings using the local Bandit installation."""
    fingerprint_severities = (
        BANDIT_SEVERITIES[BANDIT_SEVERITIES.index(fingerprint_min_severity):]
        if fingerprint_min_severity is not None else ()
    )
    report: dict[str, Any] = {"scanner": "bandit", "files": 0, "findings": []}
    try:
        root = path.resolve(strict=True)
        if not root.is_dir():
            return dict(report, status="error", summary="Audit target must be a directory.")
        with TemporaryDirectory(prefix="forgepath-audit-") as directory:
            workspace = Path(directory).resolve()
            snapshot = workspace / "source"
            snapshot.mkdir()
            report["files"] = _copy_python_files(root, snapshot)
            if not report["files"] and fingerprint_min_severity is None:
                return dict(report, status="no_files", summary="No Python files to scan.")

            output = workspace / "report.json"
            result = LocalRunner().run(ExecSpec(
                command=[
                    sys.executable, "-I", "-B", "-m", "bandit", "-q", "-r", "source",
                    "--ignore-nosec", "-x", "", "-f", "json", "-o", str(output),
                ],
                cwd=workspace,
                shell=False,
                env_allowlist=("PATH", "LANG", "LC_ALL", "LC_CTYPE"),
                timeout=120,
            ))
            if result.timed_out:
                return dict(report, status="error", summary="Bandit timed out.")
            if result.returncode == 1 and "No module named bandit" in result.stderr:
                return dict(
                    report, status="error",
                    summary="Bandit is unavailable. Install forgepath[security] in the same Python environment.",
                )
            if result.blocked or result.returncode not in (0, 1) or not output.is_file():
                return dict(report, status="error", summary=f"Bandit failed (exit {result.returncode}).")
            if output.stat().st_size > _MAX_REPORT_BYTES:
                return dict(report, status="error", summary="Bandit report exceeds 16 MiB.")
            try:
                raw = json.loads(output.read_text(encoding="utf-8"))
                if not isinstance(raw["results"], list) or not isinstance(raw["errors"], list):
                    raise ValueError("Invalid Bandit report structure.")
                metrics = raw["metrics"]
                if not isinstance(metrics, dict) or "_totals" not in metrics:
                    raise ValueError("Missing Bandit report metrics.")
                source_lines = lru_cache(maxsize=1)(_source_lines)
                findings = [
                    _normalize_finding(
                        row, snapshot, fingerprint_severities=fingerprint_severities,
                        source_lines=source_lines,
                    )
                    for row in raw["results"]
                ]
            except (IndexError, KeyError, SyntaxError, TypeError, ValueError):
                return dict(report, status="error", summary="Bandit produced an invalid report.")
            report["findings"] = findings
            if raw["errors"]:
                return dict(report, status="error", summary=f"Bandit could not scan {len(raw['errors'])} file(s).")
            if len(metrics) - 1 != report["files"]:
                return dict(report, status="error", summary="Bandit report does not cover all selected files.")
            if result.returncode != int(bool(findings)):
                return dict(report, status="error", summary="Bandit exit code and report disagree.")
            if findings:
                return dict(report, status="findings", summary=f"Bandit reported {len(findings)} finding(s).")
            return dict(report, status="clean", summary="Bandit reported no findings.")
    except (OSError, RuntimeError, ValueError):
        return dict(report, status="error", summary="Could not read the audit target or prepare the scan.")


def compare_bandit_reports(
    baseline: dict[str, Any], candidate: dict[str, Any], *, min_severity: str,
) -> dict[str, Any]:
    """Build the J5 observation for new findings at or above the configured severity."""
    for label, report in (("baseline", baseline), ("candidate", candidate)):
        if report["status"] not in {"clean", "findings"}:
            return {
                "status": "error", "success": False, "returncode": None,
                "summary": f"Bandit {label}: {report['summary']}",
            }

    severities = BANDIT_SEVERITIES[BANDIT_SEVERITIES.index(min_severity):]
    remaining = Counter(
        row["_fingerprint"] for row in baseline["findings"] if row["severity"] in severities
    )
    added = []
    for row in candidate["findings"]:
        if row["severity"] not in severities:
            continue
        key = row["_fingerprint"]
        if remaining[key]:
            remaining[key] -= 1
        else:
            added.append(row)
    if added:
        locations = ", ".join(f"{row['rule_id']} {row['path']!r}:{row['line']}" for row in added[:8])
        return {
            "status": "failed", "success": False, "returncode": 1,
            "summary": f"Bandit found {len(added)} new finding(s) at {min_severity} severity or higher: {locations}",
        }
    return {
        "status": "passed", "success": True, "returncode": 0,
        "summary": f"Bandit found no new findings at {min_severity} severity or higher.",
    }
