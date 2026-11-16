from __future__ import annotations

import json
from typing import Any


def _truncate_str(s: str, max_chars: int) -> tuple[str, bool]:
    if len(s) <= max_chars:
        return s, False
    head = max(0, int(max_chars * 0.7))
    tail = max(0, max_chars - head - 80)
    marker = f"\n... (truncated, {len(s)} chars total) ...\n"
    if tail > 0:
        return s[:head] + marker + s[-tail:], True
    return s[:max_chars] + "\n... (truncated)", True


def _infer_reliability(meta: dict[str, Any], result: Any) -> dict[str, Any]:
    out: dict[str, Any] = {}
    sp = str(meta.get("source_priority") or (result.get("source_priority") if isinstance(result, dict) else "") or "").lower()
    freshness = str(meta.get("freshness") or (result.get("freshness") if isinstance(result, dict) else "") or "").lower()
    status = str(meta.get("status") or (result.get("status") if isinstance(result, dict) else "") or "").lower()

    # reliability/confidence heuristics
    reliability = "medium"
    confidence = "medium"
    stale_risk = "unknown"

    if any(x in sp for x in ("local", "repo", "history", "primary")) or freshness in {"current-run", "local-repo"}:
        reliability, confidence = "high", "high"
        stale_risk = "low"
    elif "registry" in sp or "docs" in sp or "versioned" in sp:
        reliability, confidence = "medium", "medium"
        stale_risk = "low" if "live" in freshness or "registry" in freshness else "medium"
    elif "web" in sp or "external-live" in freshness:
        reliability, confidence = "low", "low"
        stale_risk = "high"
    elif freshness in {"cache", "cached"}:
        stale_risk = "medium"

    if status in {"error", "query_rejected", "not_configured"}:
        confidence = "low"
    if status in {"ok", "success"} and confidence == "medium" and reliability == "high":
        confidence = "high"

    # versioned sources reduce staleness risk for API facts
    if isinstance(result, dict) and result.get("version") and stale_risk in {"high", "unknown", "medium"}:
        stale_risk = "medium" if stale_risk == "high" else stale_risk

    out["reliability"] = reliability
    out["confidence"] = confidence
    out["stale_risk"] = stale_risk
    return out


def summarize_tool_result(name: str, result: Any, max_chars: int = 12000) -> tuple[str, dict[str, Any]]:
    """Return (text_for_model, meta) with consistent truncation and provenance/reliability hints."""
    meta: dict[str, Any] = {"tool": name, "truncated": False}
    if isinstance(result, (dict, list)):
        # preserve useful existing metadata keys
        if isinstance(result, dict):
            for k in (
                "freshness", "freshness_note", "source", "source_priority", "source_note",
                "status", "version", "backend", "query", "top_k", "files_scanned", "index_path",
            ):
                if k in result:
                    meta[k] = result[k]
        try:
            text = json.dumps(result, ensure_ascii=False)
        except Exception:
            text = str(result)
    else:
        text = str(result)
    meta.update(_infer_reliability(meta, result))
    text, truncated = _truncate_str(text, max_chars)
    meta["truncated"] = truncated
    meta["chars"] = len(text)
    return text, meta
