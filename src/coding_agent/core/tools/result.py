from __future__ import annotations

import json
from typing import Any


def _truncate_str(s: str, max_chars: int) -> tuple[str, bool]:
    if len(s) <= max_chars:
        return s, False
    return s[:max_chars] + f"\n... (truncated, {len(s)} chars total)", True


def summarize_tool_result(name: str, result: Any, max_chars: int = 12000) -> tuple[str, dict[str, Any]]:
    """Return (text_for_model, meta) with consistent truncation and basic provenance hints."""
    meta: dict[str, Any] = {"tool": name, "truncated": False}
    if isinstance(result, (dict, list)):
        # preserve useful existing metadata keys
        if isinstance(result, dict):
            for k in ("freshness", "freshness_note", "source", "source_priority", "source_note", "status", "version", "backend"):
                if k in result:
                    meta[k] = result[k]
        try:
            text = json.dumps(result, ensure_ascii=False)
        except Exception:
            text = str(result)
    else:
        text = str(result)
    text, truncated = _truncate_str(text, max_chars)
    meta["truncated"] = truncated
    meta["chars"] = len(text)
    return text, meta
