"""
Robust JSON extraction helpers for LLM responses.

Models may wrap JSON in prose or markdown code fences. Naive whole-string
json.loads parsing rejects such responses and causes unnecessary retries.
These helpers extract the first parseable top-level JSON object candidate and
let callers validate/normalize the schema they expect.
"""

from __future__ import annotations

import json
import re
from typing import Any


def strip_code_fences(text: str) -> str:
    """Remove markdown code fences while preserving inner content when possible."""
    if not text:
        return ""
    cleaned = text.strip()

    # Allow optional newline after opening fence (e.g. ```json {...}``` on one line)
    fence_match = re.search(
        r"```(?:json|JSON)?\s*\n?(.*?)\n?```",
        cleaned,
        re.DOTALL,
    )
    if fence_match:
        return fence_match.group(1).strip()

    # Unbalanced/malformed fences: strip opening/closing markers best-effort
    cleaned = re.sub(r"^```(?:json|JSON)?\s*\n?", "", cleaned)
    cleaned = re.sub(r"\n?```\s*$", "", cleaned)
    return cleaned.strip()


def extract_first_json_object(text: str) -> dict[str, Any] | None:
    """Extract the first parseable top-level JSON object from text.

    Scans for balanced {...} candidates while respecting JSON strings and
    escapes. If a balanced candidate fails to parse or is not a dict, search
    continues from the next '{'.
    """
    if not text:
        return None

    cleaned = strip_code_fences(text)
    n = len(cleaned)
    search_from = 0

    while search_from < n:
        start = cleaned.find("{", search_from)
        if start == -1:
            return None

        depth = 0
        in_string = False
        escaped = False
        end = -1

        for i in range(start, n):
            ch = cleaned[i]
            if in_string:
                if escaped:
                    escaped = False
                elif ch == "\\":
                    escaped = True
                elif ch == '"':
                    in_string = False
                continue

            if ch == '"':
                in_string = True
                continue
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    end = i
                    break

        if end == -1:
            search_from = start + 1
            continue

        candidate = cleaned[start : end + 1]
        try:
            parsed = json.loads(candidate)
        except json.JSONDecodeError:
            search_from = start + 1
            continue

        if isinstance(parsed, dict):
            return parsed

        search_from = start + 1

    return None


def parse_edits_json(text: str) -> list[dict[str, Any]] | None:
    """Parse edit-mode JSON: {"edits": [{"path","old_string","new_string"}, ...]}.

    old_string must be a non-empty string (anchors must not be empty). new_string
    may be an empty string. Returns edits list or None if invalid.
    """
    parsed = extract_first_json_object(text)
    if parsed is None:
        return None

    edits = parsed.get("edits")
    if not isinstance(edits, list) or len(edits) == 0:
        return None

    out: list[dict[str, Any]] = []
    for e in edits:
        if not isinstance(e, dict):
            return None
        path = e.get("path")
        old_string = e.get("old_string")
        new_string = e.get("new_string")
        if not isinstance(path, str) or not path:
            return None
        if not isinstance(old_string, str) or not old_string:
            return None
        if not isinstance(new_string, str):
            return None
        out.append({"path": path, "old_string": old_string, "new_string": new_string})
    return out


def parse_plan_dict(text: str) -> dict[str, Any] | None:
    """Parse a planner JSON object with minimally required fields.

    Callers may apply additional normalization (e.g. filtering files_to_read
    items) to preserve existing behavior.
    """
    parsed = extract_first_json_object(text)
    if parsed is None:
        return None
    if not isinstance(parsed.get("files_to_read"), list):
        return None
    if not isinstance(parsed.get("plan"), str):
        return None
    return parsed


def parse_tool_action_dict(text: str) -> dict[str, Any] | None:
    """Parse a tool-loop action object: {"tool":..., "args":...} or {"final":...}."""
    parsed = extract_first_json_object(text)
    if parsed is None:
        return None
    if "tool" in parsed or "final" in parsed:
        return parsed
    return None
