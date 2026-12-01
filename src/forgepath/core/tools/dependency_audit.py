from __future__ import annotations

import json
import os
import re
import stat
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from .exec import ExecSpec, LocalRunner

_MAX_REQUIREMENTS_BYTES = 1024 * 1024
_MAX_REPORT_BYTES = 16 * 1024 * 1024
_SHA256_HASH = re.compile(r"sha256:[0-9a-fA-F]{64}")
_ADVISORY_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}")


def _locked_requirements(path: Path) -> dict[str, str]:
    from packaging.requirements import Requirement
    from packaging.utils import canonicalize_name
    from packaging.version import Version

    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags), "rb") as source:
        if not stat.S_ISREG(os.fstat(source.fileno()).st_mode):
            raise ValueError("Requirements must be a regular file.")
        payload = source.read(_MAX_REQUIREMENTS_BYTES + 1)
    if len(payload) > _MAX_REQUIREMENTS_BYTES:
        raise ValueError("Requirements file exceeds 1 MiB.")
    try:
        text = payload.decode("utf-8-sig")
    except UnicodeError as exc:
        raise ValueError("Requirements must be UTF-8.") from exc

    pins: dict[str, str] = {}
    pending: list[str] = []
    for number, line in enumerate(text.splitlines(), start=1):
        content = re.split(r"(?<=\s)#", line.strip(), maxsplit=1)[0].strip()
        if not content or content.startswith("#"):
            continue
        if content.endswith("\\"):
            pending.append(content[:-1].rstrip())
            continue
        entry, *hashes = re.split(r"(?<=\s)--hash(?:=|\s)", " ".join([*pending, content]))
        pending.clear()
        try:
            if any(not _SHA256_HASH.fullmatch(value.strip()) for value in hashes):
                raise ValueError("Invalid SHA-256 hash.")
            requirement = Requirement(entry.strip())
            specs = list(requirement.specifier)
            if requirement.url or len(specs) != 1 or specs[0].operator != "==":
                raise ValueError("Expected an exact pin.")
            version = str(Version(specs[0].version))
        except ValueError as exc:
            raise ValueError(f"Requirements line {number} must use a pinned distribution and version (name==version).") from exc
        if requirement.marker is not None and not requirement.marker.evaluate():
            continue
        name = canonicalize_name(requirement.name)
        if name in pins and Version(pins[name]) != Version(version):
            raise ValueError(f"Requirements line {number} conflicts with an earlier pin.")
        pins[name] = version
    if pending:
        raise ValueError("Requirements ends with an unfinished line continuation.")
    return pins


def _parse_report(raw: Any, pins: dict[str, str]) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    from packaging.utils import canonicalize_name
    from packaging.version import Version

    rows = raw["dependencies"]
    if not isinstance(rows, list) or raw.get("fixes") != []:
        raise ValueError("Unexpected report structure.")
    findings: list[dict[str, Any]] = []
    skipped: list[dict[str, str]] = []
    remaining = set(pins)
    for row in rows:
        name = canonicalize_name(row["name"])
        if name not in remaining:
            raise ValueError("Unexpected or duplicate package in report.")
        remaining.remove(name)
        version = pins[name]
        if "skip_reason" in row:
            skipped.append({"package": name, "version": version})
            continue
        vulns = row["vulns"]
        if Version(row["version"]) != Version(version) or not isinstance(vulns, list):
            raise ValueError("Package version or advisories do not match the scan input.")
        for vuln in vulns:
            advisory_id = vuln["id"]
            aliases = vuln.get("aliases", [])
            fixes = vuln["fix_versions"]
            if not isinstance(aliases, list) or not isinstance(fixes, list) or not all(
                isinstance(value, str) and _ADVISORY_ID.fullmatch(value) for value in [advisory_id, *aliases]
            ):
                raise ValueError("Unexpected advisory metadata.")
            findings.append({
                "package": name, "version": version, "id": advisory_id,
                "aliases": sorted(set(aliases)), "fix_versions": [str(Version(value)) for value in fixes],
            })
    if remaining:
        raise ValueError("Report did not account for each selected package.")
    return findings, skipped


def run_dependency_audit(repo: Path, requirements: Path) -> dict[str, Any]:
    """Check explicitly pinned Python dependencies against PyPI advisories."""
    report: dict[str, Any] = {"scanner": "pip-audit", "packages": 0, "findings": [], "skipped": []}
    try:
        root = repo.resolve(strict=True)
        if not root.is_dir():
            raise ValueError("Audit target must be a directory.")
        path = (root / requirements).resolve(strict=True)
        if not requirements.is_absolute() and not path.is_relative_to(root):
            raise ValueError("Relative requirements path must stay inside the audit directory.")
        pins = _locked_requirements(path)
    except ImportError:
        return dict(report, status="error", summary="Install forgepath[security] in the same Python environment.")
    except ValueError as exc:
        return dict(report, status="error", summary=str(exc))
    except (OSError, RuntimeError):
        return dict(report, status="error", summary="Could not read the pinned requirements file.")
    report["packages"] = len(pins)
    if not pins:
        return dict(report, status="no_dependencies", summary="No dependencies selected for this Python environment.")

    try:
        with TemporaryDirectory(prefix="forgepath-dependencies-") as directory:
            workspace = Path(directory)
            manifest = workspace / "requirements.txt"
            output = workspace / "report.json"
            manifest.write_text("".join(f"{name}=={version}\n" for name, version in sorted(pins.items())), encoding="utf-8")
            result = LocalRunner().run(ExecSpec(
                command=[
                    sys.executable, "-I", "-B", "-m", "pip_audit", "--requirement", str(manifest),
                    "--no-deps", "--disable-pip", "--vulnerability-service", "pypi",
                    "--format", "json", "--output", str(output), "--progress-spinner", "off",
                    "--desc", "off", "--aliases", "on", "--cache-dir", str(workspace / "cache"),
                    "--timeout", "10",
                ],
                cwd=workspace,
                shell=False,
                env_allowlist=("PATH", "LANG", "LC_ALL", "LC_CTYPE"),
                timeout=120,
            ))
            if result.timed_out:
                return dict(report, status="error", summary="pip-audit timed out.")
            if result.returncode == 1 and "No module named pip_audit" in result.stderr:
                return dict(report, status="error", summary="pip-audit is unavailable. Install forgepath[security] in the same Python environment.")
            if result.blocked or result.returncode not in (0, 1) or not output.is_file():
                return dict(report, status="error", summary="pip-audit could not complete the PyPI advisory lookup.")
            if output.stat().st_size > _MAX_REPORT_BYTES:
                return dict(report, status="error", summary="pip-audit report exceeds 16 MiB.")
            try:
                raw = json.loads(output.read_text(encoding="utf-8"))
                findings, skipped = _parse_report(raw, pins)
            except (AttributeError, KeyError, RecursionError, TypeError, ValueError):
                return dict(report, status="error", summary="pip-audit produced an invalid or incomplete report.")
    except (OSError, RuntimeError):
        return dict(report, status="error", summary="Could not prepare or read the pip-audit report.")

    report.update(findings=findings, skipped=skipped)
    if skipped:
        return dict(report, status="error", summary=f"pip-audit skipped {len(skipped)} of {len(pins)} package(s).")
    if result.returncode != int(bool(findings)):
        return dict(report, status="error", summary="pip-audit exit code and report disagree.")
    status = "findings" if findings else "clean"
    return dict(report, status=status, summary=f"pip-audit checked {len(pins)} package(s) and reported {len(findings)} finding(s).")
