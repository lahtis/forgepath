"""Advisory classification of text from an already inspected FPP archive."""

from __future__ import annotations

import math
import tomllib
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from .prompt_guard import PromptGuard


def _text_fields(value: Any, path: str = "") -> Iterator[tuple[str, str]]:
    if isinstance(value, dict):
        for key, child in value.items():
            field = f"{path}.{key}" if path else key
            yield from _text_fields(child, field)
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from _text_fields(child, f"{path}[{index}]")
    elif isinstance(value, str) and value.strip():
        yield path, value


def inspect_content(
    members: dict[str, bytes], model_path: Path, threshold: float
) -> dict[str, Any]:
    candidates = sorted(
        name for name in members if name == "README.md" or name.lower().endswith(".toml")
    )
    report: dict[str, Any] = {
        "status": "unavailable",
        "model": model_path.name,
        "threshold": threshold,
        "files_total": len(candidates),
        "files_checked": 0,
        "warnings": [],
        "issues": [],
    }
    try:
        if not model_path.is_dir():
            raise ValueError("A local model directory is required")
        guard = PromptGuard(model_path)
    except Exception as exc:
        report["issues"].append({"reason": f"Cannot load local classifier ({type(exc).__name__})"})
        return report

    for name in candidates:
        try:
            text = members[name].decode("utf-8")
            fields = (
                [(None, text)] if name == "README.md" else _text_fields(tomllib.loads(text))
            )
            for field, content in fields:
                worst = None
                for start, end, score in guard.scores(content):
                    if not math.isfinite(score) or not 0 <= score <= 1:
                        raise ValueError("Invalid classifier score")
                    if score >= threshold and (worst is None or score > worst[2]):
                        worst = (start, end, score)
                if worst is None:
                    continue
                start, end, score = worst
                warning = {
                    "file": name,
                    "role": "test_data" if name.lower() == "test-cases.toml" else "package_text",
                    "score": score,
                }
                if field is None:
                    warning["line_start"] = content.count("\n", 0, start) + 1
                    warning["line_end"] = content.count("\n", 0, end) + 1
                else:
                    warning["field"] = field
                report["warnings"].append(warning)
        except Exception as exc:
            report["issues"].append({"file": name, "reason": f"Check incomplete ({type(exc).__name__})"})
        else:
            report["files_checked"] += 1
    report["status"] = "partial" if report["issues"] else "completed"
    return report
