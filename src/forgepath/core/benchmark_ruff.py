"""Ruff acceptance for the bundled diff/edit benchmark."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from .redaction import scrub_secret_text
from .tools.exec import run_subprocess

REPAIR_SLUG = "-fix-ruff-i001-in-test-app-py-"
REPAIR_FILE = "test_app.py"


def collect_findings(repo: Path) -> list[dict[str, Any]]:
    repo = repo.resolve()
    result = run_subprocess(
        [
            sys.executable, "-P", "-m", "ruff", "check", "--isolated", "--no-cache",
            "--ignore-noqa", "--no-respect-gitignore", "--select", "E4,E7,E9,F,I",
            "--output-format", "json", ".",
        ],
        cwd=repo,
        timeout=120,
        max_output_chars=200_000,
        on_output=lambda _stream, _line: None,
    )
    if result.timed_out or result.blocked or result.returncode not in {0, 1}:
        raise RuntimeError(f"Ruff did not complete: {result.stderr.strip()[:500]}")
    if "No module named ruff" in result.stderr:
        raise RuntimeError("Ruff is unavailable to the benchmark Python interpreter.")
    try:
        rows = json.loads(result.stdout)
        if not isinstance(rows, list) or bool(rows) != (result.returncode == 1):
            raise ValueError("unexpected Ruff result")
        findings = []
        source_lines: dict[Path, list[bytes]] = {}
        for row in rows:
            path = Path(row["filename"])
            relative_path = path.relative_to(repo)
            if not path.resolve().is_relative_to(repo):
                raise ValueError(f"diagnostic path escapes the benchmark repository: {relative_path}")
            if path not in source_lines:
                source_lines[path] = path.read_bytes().splitlines()
            start = row["location"]["row"]
            end = row["end_location"]["row"]
            if end > start and row["end_location"]["column"] == 1:
                end -= 1
            snippet = b"\n".join(source_lines[path][start - 1:end])
            findings.append({
                "path": relative_path.as_posix(),
                "code": row["code"],
                "message": row["message"],
                "line": start,
                "source_sha256": hashlib.sha256(snippet).hexdigest(),
                **({"import_replacement": row["fix"]["edits"][0]["content"]}
                   if row["code"] == "I001" and row.get("fix") and len(row["fix"]["edits"]) == 1 else {}),
            })
        return findings
    except (ValueError, KeyError, TypeError) as exc:
        raise RuntimeError(f"Could not read Ruff diagnostics: {exc}") from exc


def write_baseline(repo: Path, baseline_path: Path) -> None:
    findings = collect_findings(repo)
    source = (repo / REPAIR_FILE).read_bytes()
    before = b"from app import greet, farewell, shout\n"
    if source.count(before) != 1 or not any(
        item["path"] == REPAIR_FILE and item["code"] == "I001" for item in findings
    ):
        raise RuntimeError("The benchmark baseline is missing the intended I001 repair.")
    expected = source.replace(before, b"from app import farewell, greet, shout\n", 1)
    baseline_path.write_text(
        json.dumps({"findings": findings, "repaired_test_sha256": hashlib.sha256(expected).hexdigest()}, indent=2)
        + "\n",
        encoding="utf-8",
    )


def compare_ruff(repo: Path, baseline_path: Path, task_slug: str) -> dict[str, Any]:
    baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
    fields = ("path", "code", "message", "source_sha256")
    counts = Counter(tuple(item[field] for field in fields) for item in baseline["findings"])
    findings = collect_findings(repo)
    introduced = []
    for item in findings:
        key = tuple(item[field] for field in fields)
        if counts[key]:
            counts[key] -= 1
        else:
            introduced.append(item)

    reasons = []
    details = []
    if introduced:
        reasons.append(f"new={len(introduced)}")
        details.extend(f"{item['path']}:{item['line']}: {item['code']} {item['message']}" for item in introduced[:8])
        for item in introduced[:8]:
            if item.get("import_replacement"):
                details.append(f"Ruff's exact import-block replacement for {item['path']}:\n{item['import_replacement'][:360]}")
        if any(item["code"] == "F401" for item in introduced[:8]):
            details.append(
                "F401 repair: if the task explicitly asks for this import, keep it and use the "
                "imported name in the requested code or annotation. Remove only imports the task does not require."
            )
        misplaced = next((item for item in introduced[:8] if item["code"] == "E402"), None)
        if misplaced:
            source = (repo.resolve() / misplaced["path"]).read_bytes().splitlines()[:15]
            excerpt = b"\n".join(source).decode("utf-8", errors="replace")
            details.append(f"First 15 lines of {misplaced['path']} (candidate):\n{excerpt[:480]}")
            details.append(
                "E402 repair: place the flagged import in the module's top-level import block, "
                "after any module docstring and __future__ imports and before the first function "
                "or other statement. If there is no import block, insert it above the first "
                "definition. Build the replacement against the original file, with the import "
                "only at the top and the requested annotation change as a separate edit."
            )
    if REPAIR_SLUG in task_slug:
        target = repo / REPAIR_FILE
        if not target.is_file() or hashlib.sha256(target.read_bytes()).hexdigest() != baseline["repaired_test_sha256"]:
            reasons.append("repair_incomplete")
            details.append(f"Sort the imports in {REPAIR_FILE} and preserve the rest of that file.")
    passed = not reasons
    return {
        "status": "passed" if passed else "failed",
        "success": passed,
        "returncode": 0 if passed else 1,
        "summary": "\n".join(details) if details else "Ruff benchmark check passed.",
        "verdict": "ruff_ok" if passed else f"ruff_fail({','.join(reasons)})",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["baseline", "compare"])
    parser.add_argument("repo", type=Path)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("task", nargs="?", default="")
    args = parser.parse_args()
    try:
        if args.command == "baseline":
            write_baseline(args.repo, args.baseline)
        else:
            verdict = compare_ruff(args.repo, args.baseline, args.task)["verdict"]
            sys.stdout.write(f"{verdict}\n")
    except (OSError, RuntimeError, ValueError, KeyError, TypeError) as exc:
        parser.exit(2, f"Benchmark Ruff check: {scrub_secret_text(str(exc))}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
