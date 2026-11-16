from __future__ import annotations

import json
import re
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


def _source_specific_signals(meta: dict[str, Any], result: Any) -> tuple[dict[str, Any], list[str], list[str]]:
    """Return (overrides, warnings, conflicts) from result-aware heuristics."""
    overrides: dict[str, Any] = {}
    warnings: list[str] = []
    conflicts: list[str] = []
    if not isinstance(result, dict):
        return overrides, warnings, conflicts

    sp = str(meta.get("source_priority") or result.get("source_priority") or "").lower()
    source = str(meta.get("source") or result.get("source") or "").lower()
    freshness = str(meta.get("freshness") or result.get("freshness") or "").lower()
    status = str(meta.get("status") or result.get("status") or "").lower()
    version = result.get("version")
    yanked = result.get("yanked")

    # Package/registry-specific
    if "registry" in sp or source in {"pypi", "npm", "crates.io"}:
        if yanked:
            overrides.update({"confidence": "low", "stale_risk": "high"})
            warnings.append("Package version is marked yanked/deprecated in registry; avoid using without verification.")
        if not version and status not in {"error", "not_configured"}:
            overrides.setdefault("confidence", "medium")
            warnings.append("No resolved package version in result; version-specific API assumptions may be unsafe.")
        if result.get("release_time") or result.get("available_versions_tail"):
            overrides.setdefault("stale_risk", "low" if "live" in freshness else "medium")

    # Docs-specific
    if "docs" in sp or "doc" in source:
        if version:
            overrides.setdefault("stale_risk", "low")
        else:
            overrides.setdefault("stale_risk", "medium")
            warnings.append("Documentation result is not explicitly version-pinned; verify against the resolved dependency version.")
        if not result.get("documentation_links"):
            overrides["confidence"] = "low"
            warnings.append("No documentation links found; result may be incomplete.")

    # Web-specific
    if "web" in sp or "external" in freshness or source in {"web"}:
        overrides.update({"reliability": "low", "confidence": "low", "stale_risk": "high"})
        if status == "ok":
            warnings.append("External web result: may be outdated or version-mismatched; cross-check with repo/versioned docs/registries.")
        if isinstance(result.get("results"), list) and not result.get("results"):
            warnings.append("Web search returned no results; treat as inconclusive.")

    # Local/index-specific
    if any(x in sp for x in ("primary", "local", "repo")):
        backend = str(result.get("backend") or meta.get("backend") or "")
        if "index" in backend:
            warnings.append("Semantic index result may be stale if repository changed since last index build; rebuild index if needed.")
            overrides.setdefault("stale_risk", "medium")

    # Generic errors/not configured
    if status in {"error", "query_rejected", "not_configured"}:
        overrides["confidence"] = "low"
        if status == "not_configured":
            warnings.append("Tool/source not configured; result is unavailable rather than authoritative.")

    return overrides, warnings, conflicts


def _infer_reliability(meta: dict[str, Any], result: Any) -> dict[str, Any]:
    out: dict[str, Any] = {}
    sp = str(meta.get("source_priority") or (result.get("source_priority") if isinstance(result, dict) else "") or "").lower()
    freshness = str(meta.get("freshness") or (result.get("freshness") if isinstance(result, dict) else "") or "").lower()
    status = str(meta.get("status") or (result.get("status") if isinstance(result, dict) else "") or "").lower()

    # base heuristics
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

    if isinstance(result, dict) and result.get("version") and stale_risk in {"high", "unknown", "medium"}:
        stale_risk = "medium" if stale_risk == "high" else stale_risk

    overrides, warnings, conflicts = _source_specific_signals({**meta, "source_priority": sp, "freshness": freshness, "status": status}, result)
    reliability = overrides.get("reliability", reliability)
    confidence = overrides.get("confidence", confidence)
    stale_risk = overrides.get("stale_risk", stale_risk)

    out["reliability"] = reliability
    out["confidence"] = confidence
    out["stale_risk"] = stale_risk
    if warnings:
        out["reliability_warnings"] = warnings[:6]
    if conflicts:
        out["context_conflicts"] = conflicts[:6]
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
                "name", "library", "ecosystem",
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


def extract_observation(result_meta: dict[str, Any], result: Any) -> dict[str, Any] | None:
    """Extract a compact observation for cross-tool conflict/staleness tracking."""
    if not isinstance(result, dict):
        return None
    obs: dict[str, Any] = {
        "tool": result_meta.get("tool"),
        "source_priority": result_meta.get("source_priority") or result.get("source_priority"),
        "freshness": result_meta.get("freshness") or result.get("freshness"),
        "status": result_meta.get("status") or result.get("status"),
        "confidence": result_meta.get("confidence"),
        "stale_risk": result_meta.get("stale_risk"),
    }
    # package/library identity
    name = result.get("name") or result.get("library")
    ecosystem = result.get("ecosystem") or result.get("source")
    if name:
        obs["subject"] = str(name).lower()
        obs["subject_type"] = "package_or_library"
        if ecosystem:
            obs["ecosystem"] = str(ecosystem).lower()
        if result.get("version"):
            obs["version"] = str(result.get("version"))
    elif result_meta.get("tool") in {"semantic_search", "grep"}:
        obs["subject_type"] = "search"
        obs["query"] = result.get("query") or result_meta.get("query")
        obs["backend"] = result.get("backend") or result_meta.get("backend")
    else:
        # keep lightweight generic observations only when useful
        if not any(k in result for k in ("version", "yanked", "freshness_note")):
            return None
    return obs


def detect_context_conflicts(observations: list[dict[str, Any]]) -> list[str]:
    """Detect simple cross-observation conflicts/staleness risks."""
    conflicts: list[str] = []
    by_subject: dict[tuple[str, str], dict[str, set[str]]] = {}
    web_used = False
    local_seen = False
    for obs in observations or []:
        sp = str(obs.get("source_priority") or "").lower()
        if "web" in sp or "last-resort" in sp or ("external" in sp and "docs" not in sp and "registry" not in sp):
            web_used = True
        if any(x in sp for x in ("local", "repo", "primary", "history")):
            local_seen = True
        if obs.get("subject_type") == "package_or_library":
            key = (str(obs.get("ecosystem") or ""), str(obs.get("subject") or ""))
            versions = by_subject.setdefault(key, {}).setdefault("versions", set())
            ver = obs.get("version")
            if ver:
                versions.add(str(ver))
            if obs.get("stale_risk") == "high":
                conflicts.append(f"High staleness risk for {key[1] or 'dependency'} ({key[0] or 'unknown ecosystem'}); verify against authoritative/versioned source.")
    for (eco, subject), data in by_subject.items():
        versions = sorted(v for v in data.get("versions", set()) if v)
        if len(versions) > 1:
            conflicts.append(f"Version conflict detected for {subject or 'package'} ({eco or 'ecosystem'}): observed versions {', '.join(versions[:5])}. Prefer resolved/lockfile-compatible version.")
    if web_used and local_seen:
        conflicts.append("External web information was used alongside local repository evidence; prefer repo/versioned sources if they disagree.")
    # de-dup preserving order
    seen = set()
    uniq = []
    for c in conflicts:
        if c in seen:
            continue
        seen.add(c)
        uniq.append(c)
    return uniq[:8]
