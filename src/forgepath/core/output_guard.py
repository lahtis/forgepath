"""Universal, model-agnostic LLM output guard.

All LLM responses should pass through this check at a single choke point.
The guard classifies obvious bad outputs (empty, truncated, refusal, invalid JSON,
schema/shape errors, empty useful result). It does not "guess" fixes; retries belong
to the caller/router.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

try:
    from .json_utils import diagnose_edits_json, extract_first_json_object
except Exception:  # pragma: no cover
    diagnose_edits_json = None  # type: ignore
    extract_first_json_object = None  # type: ignore


REFUSAL_PATTERNS = [
    r"\bI cannot\b",
    r"\bI can't\b",
    r"\bI'm sorry\b",
    r"\bAs an AI\b",
    r"\bI am unable\b",
    r"\bI won't be able to\b",
]


@dataclass
class GuardResult:
    ok: bool
    error_type: str = ""
    details: dict[str, Any] = field(default_factory=dict)
    text: str = ""
    failure_class: str = ""

    def __post_init__(self) -> None:
        if not self.failure_class:
            self.failure_class = str(self.details.get("failure_class") or self.error_type or "")


class OutputGuardError(ValueError):
    def __init__(self, result: GuardResult):
        self.result = result
        super().__init__(result.error_type or "output_guard_failed")


def _validate_schema(data: Any, schema: dict[str, Any]) -> str | None:
    """Minimal schema check (required keys only)."""
    if not isinstance(schema, dict):
        return None
    required = schema.get("required", [])
    if not isinstance(data, dict):
        return "expected a JSON object" if required or schema.get("type") == "object" else None
    for key in required:
        if key not in data:
            return f"missing required key: {key}"
    return None


def guard_output(
    text: str | None,
    *,
    role: str = "",
    expected: str = "text",  # text | json | edit_json | diff
    schema: dict[str, Any] | None = None,
    finish_reason: str | None = None,
    min_length: int = 1,
) -> GuardResult:
    raw = text or ""
    details: dict[str, Any] = {"role": role, "expected": expected}
    if finish_reason:
        details["finish_reason"] = finish_reason

    if finish_reason == "length":
        return GuardResult(False, "truncated", details, raw)

    stripped = raw.strip()
    if not stripped:
        return GuardResult(False, "empty_response", details, raw)

    if len(stripped) < min_length:
        details["length"] = len(stripped)
        return GuardResult(False, "too_short", details, raw)

    # Refusal detection: only for plain text or when JSON parsing fails badly;
    # avoid false positives inside valid structured outputs.
    if expected == "text":
        for pat in REFUSAL_PATTERNS:
            if re.search(pat, raw, re.IGNORECASE):
                details["pattern"] = pat
                return GuardResult(False, "refusal", details, raw)

    if expected in ("json", "edit_json"):
        data: Any = None
        if expected == "edit_json" and callable(diagnose_edits_json):
            _edits, failure_class, detail = diagnose_edits_json(raw)
            if failure_class:
                details["failure_class"] = failure_class
                if detail:
                    details["reason"] = str(detail)[:200]
                for pat in REFUSAL_PATTERNS:
                    if re.search(pat, raw, re.IGNORECASE):
                        details["pattern"] = pat
                        return GuardResult(False, "refusal", details, raw)
                err_type = "invalid_json"
                if failure_class in {"missing_edits", "invalid_edits_schema", "schema_not_object"}:
                    err_type = "schema_error"
                    if failure_class == "invalid_edits_schema" and detail == "edits_empty":
                        err_type = "empty_result"
                return GuardResult(False, err_type, details, raw)
            # parseable edit json; get object for schema check
            if callable(extract_first_json_object):
                data = extract_first_json_object(raw)
        else:
            try:
                data = json.loads(raw)
            except (ValueError, RecursionError) as exc:
                if callable(extract_first_json_object):
                    data = extract_first_json_object(raw)
                if data is None:
                    for pat in REFUSAL_PATTERNS:
                        if re.search(pat, raw, re.IGNORECASE):
                            details["pattern"] = pat
                            return GuardResult(False, "refusal", details, raw)
                    if isinstance(exc, json.JSONDecodeError):
                        details["pos"] = exc.pos
                        details["msg"] = exc.msg
                    else:
                        details["reason"] = "decode_failed"
                    details["failure_class"] = "json_decode_error"
                    return GuardResult(False, "invalid_json", details, raw)

        if expected == "edit_json":
            if not isinstance(data, dict) or "edits" not in data:
                details["reason"] = "missing top-level edits"
                details["failure_class"] = "missing_edits"
                return GuardResult(False, "schema_error", details, raw)
            edits = data.get("edits")
            if not isinstance(edits, list):
                details["reason"] = "edits_not_list"
                details["failure_class"] = "invalid_edits_schema"
                return GuardResult(False, "schema_error", details, raw)
            if len(edits) == 0:
                details["reason"] = "edits_empty"
                details["failure_class"] = "empty_result"
                return GuardResult(False, "empty_result", details, raw)

        if schema is not None:
            err = _validate_schema(data, schema)
            if err:
                details["reason"] = err
                return GuardResult(False, "schema_error", details, raw)

        return GuardResult(True, "", details, raw)

    return GuardResult(True, "", details, raw)
