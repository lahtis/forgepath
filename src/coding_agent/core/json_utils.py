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


def diagnose_edits_json(text: str) -> tuple[list[dict[str, Any]] | None, str | None, str | None]:
    """Parse edit-mode JSON and return (edits, failure_class, detail).

    failure_class is None on success. Classes are intentionally coarse and safe
    for audit/trace (no raw model content).
    """
    raw = text or ""
    if not raw.strip():
        return None, "empty_response", "empty_or_whitespace"

    cleaned = strip_code_fences(raw)
    if "{" not in cleaned:
        return None, "no_json_object", "no_brace_found"

    parsed = extract_first_json_object(raw)
    if parsed is None:
        # Distinguish likely truncation/unbalanced from other parse failures.
        opens = cleaned.count("{")
        closes = cleaned.count("}")
        if opens > closes:
            return None, "truncated_json", "unbalanced_braces"
        # Try direct parse for a clearer signal; keep detail short.
        try:
            json.loads(cleaned)
            return None, "schema_not_object", "json_not_object"
        except json.JSONDecodeError as e:
            return None, "json_decode_error", f"{e.msg}@{e.lineno}:{e.colno}"
        except Exception:
            return None, "json_decode_error", "decode_failed"

    edits = parsed.get("edits")
    if "edits" not in parsed:
        return None, "missing_edits", "missing_edits_key"
    if not isinstance(edits, list):
        return None, "invalid_edits_schema", "edits_not_list"
    if len(edits) == 0:
        return None, "invalid_edits_schema", "edits_empty"

    out: list[dict[str, Any]] = []
    for i, e in enumerate(edits):
        if not isinstance(e, dict):
            return None, "invalid_edits_schema", f"edit_{i}_not_object"
        path = e.get("path")
        old_string = e.get("old_string")
        new_string = e.get("new_string")
        if not isinstance(path, str) or not path:
            return None, "invalid_edits_schema", f"edit_{i}_path"
        if not isinstance(old_string, str):
            return None, "invalid_edits_schema", f"edit_{i}_old_string"
        if not isinstance(new_string, str):
            return None, "invalid_edits_schema", f"edit_{i}_new_string"
        # Empty old_string is allowed only as an explicit prepend/insert-at-start anchor.
        # Validation/simulation handles the semantics; schema accepts it here.
        out.append({"path": path, "old_string": old_string, "new_string": new_string})
    return out, None, None


def parse_edits_json(text: str) -> list[dict[str, Any]] | None:
    """Parse edit-mode JSON: {"edits": [{"path","old_string","new_string"}, ...]}.

    old_string must be a string. Empty old_string is allowed as prepend-at-file-start
    anchor (validated/simulated by orchestrator). new_string may be an empty string.
    Returns edits list or None if invalid.
    """
    edits, _, _ = diagnose_edits_json(text)
    return edits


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
