from __future__ import annotations

import argparse
import json
import math
import os
import re
import sqlite3
import time
import tomllib
from dataclasses import asdict
from pathlib import Path

from forgepath.core.audit import AuditEvent, audit_log_from_config, get_request_id, now_iso
from forgepath.core.config import AgentConfig, resolve_config_path, write_config_text
from forgepath.core.model_sync import fetch_model_ids, suggest_available_model
from forgepath.core.state_db import ProviderHealthRow, QuotaLimitRow, StateDB
from forgepath.core.utils.safe_http_common import MAX_RESPONSE_BYTES

from ._helpers import EXIT_CONFIG, eprint, print_json, scrub_cli_text


def add_providers_parser(subparsers: argparse._SubParsersAction) -> None:
    p = subparsers.add_parser("providers", help="Check configured providers and models")
    sub = p.add_subparsers(dest="providers_command", required=True)

    p_check = sub.add_parser("check", help="Check provider /models endpoints against configured models")
    p_check.add_argument("--repo", type=str, default=".", help="Repository path for config resolution")
    p_check.add_argument("--config", type=str, default=None, help="Explicit config path")
    p_check.add_argument("--json", action="store_true", help="Output as JSON")
    p_check.add_argument("--no-mark", action="store_true", help="Do not mark missing models in state DB")
    p_check.add_argument("--timeout", type=float, default=15.0, help="HTTP timeout seconds")
    p_check.add_argument("--suggest", action="store_true", help="Show data-driven replacement suggestions (no writes)")
    p_check.add_argument("--task-class", type=str, default=None, help="Prefer model_stats for this task class (e.g. rename, refactor)")
    p_check.add_argument("--apply", action="store_true", help="Apply data-driven 1:1 suggestion (requires agent.auto_sync_models=apply)")
    p_check.add_argument("--force-apply", action="store_true", help="Allow apply in --json/CI contexts (still requires guardrails)")
    p_check.set_defaults(func=cmd_check)

    p_suggest = sub.add_parser("suggest", help="Show data-driven model replacement suggestions (no writes)")
    p_suggest.add_argument("--repo", type=str, default=".", help="Repository path for config resolution")
    p_suggest.add_argument("--config", type=str, default=None, help="Explicit config path")
    p_suggest.add_argument("--json", action="store_true", help="Output as JSON")
    p_suggest.add_argument("--no-mark", action="store_true", help="Do not mark missing models in state DB")
    p_suggest.add_argument("--timeout", type=float, default=15.0, help="HTTP timeout seconds")
    p_suggest.add_argument("--task-class", type=str, default=None, help="Prefer model_stats for this task class (e.g. rename, refactor)")
    p_suggest.add_argument("--apply", action="store_true", help="Apply data-driven 1:1 suggestion (requires agent.auto_sync_models=apply)")
    p_suggest.add_argument("--force-apply", action="store_true", help="Allow apply in --json/CI contexts (still requires guardrails)")
    p_suggest.set_defaults(func=cmd_check, suggest=True)

    p_sync = sub.add_parser("sync", help="Sync configured provider models against live /models (dry-run by default)")
    p_sync.add_argument("--repo", type=str, default=".", help="Repository path for config resolution")
    p_sync.add_argument("--config", type=str, default=None, help="Explicit config path")
    p_sync.add_argument("--json", action="store_true", help="Output as JSON")
    p_sync.add_argument("--timeout", type=float, default=15.0, help="HTTP timeout seconds")
    p_sync.add_argument("--apply", action="store_true", help="Write changes to config.toml (creates timestamped backup in ~/.config/forgepath/backup/)")
    p_sync.add_argument("--no-mark", action="store_true", help="Do not mark missing models in state DB")
    p_sync.set_defaults(func=cmd_sync)

    p_stats = sub.add_parser("stats", help="Show local model quality stats from state_db (opt-in aggregates)")
    p_stats.add_argument("--repo", type=str, default=".", help="Repository path for config resolution")
    p_stats.add_argument("--config", type=str, default=None, help="Explicit config path")
    p_stats.add_argument("--json", action="store_true", help="Output as JSON")
    p_stats.add_argument("--provider", type=str, default=None, help="Filter by provider name")
    p_stats.add_argument("--model", type=str, default=None, help="Filter by model name")
    p_stats.add_argument("--task-class", type=str, default=None, help="Show task-class breakdown/filter (requires task-class stats)")
    p_stats.set_defaults(func=cmd_stats)

    p_quality = sub.add_parser("quality", help="Compare evaluated benchmark and live model quality")
    p_quality.add_argument("--repo", default=".", help="Repository path for config resolution")
    p_quality.add_argument("--config", help="Explicit config path")
    p_quality.add_argument("--task-class", default="unclassified", help="Recorded task class")
    p_quality.add_argument("--mode", choices=("edit", "diff"), required=True, help="Change mode")
    p_quality.add_argument("--json", action="store_true", help="Output as JSON")
    p_quality.set_defaults(func=cmd_quality)

    p_quotas = sub.add_parser("quotas", help="Read or import quota limits in the state database")
    p_quotas.add_argument("--repo", default=".", help="Repository path for config resolution")
    p_quotas.add_argument("--config", help="Explicit config path")
    p_quotas.add_argument("--import-limits", type=Path, metavar="FILE", help="Import baseline limits from JSON")
    p_quotas.add_argument("--provider", help="Filter output by provider name")
    p_quotas.add_argument("--model", help="Filter output by model name")
    p_quotas.add_argument("--json", action="store_true", help="Output as JSON")
    p_quotas.set_defaults(func=cmd_quotas)

    p_probe = sub.add_parser("probe", help="Probe provider registry (read-only; chat probe opt-in)")
    p_probe.add_argument("--repo", default=".", help="Repository path for config resolution")
    p_probe.add_argument("--config", help="Explicit config path")
    p_probe.add_argument("--registry", choices=("builtin", "file"), default="builtin", help="Registry source")
    p_probe.add_argument("--registry-file", type=Path, default=None, help="Registry JSON file (used with --registry file)")
    p_probe.add_argument("--provider", action="append", default=None, help="Provider id to probe (repeatable)")
    p_probe.add_argument("--json", action="store_true", help="Output as JSON")
    p_probe.add_argument("--timeout", type=float, default=15.0, help="HTTP timeout seconds")
    p_probe.add_argument("--max-bytes", type=int, default=262144, help="Max response bytes per probe (default 262144)")
    p_probe.add_argument("--chat-probe", action="store_true", help="Opt-in: send one minimal chat completion probe")
    p_probe.add_argument("--output", type=Path, default=None, help="Write JSON report to file")
    p_probe.add_argument("--export-limit-draft", type=Path, default=None, help="Explicit: write draft limit-file skeleton(s) to directory (no guessing, unknown=null)")
    p_probe.set_defaults(func=cmd_probe)

    p_pack = sub.add_parser("pack", help="Pack a provider package directory into a .fpp archive")
    p_pack.add_argument("source", type=Path, help="Provider package source directory")
    p_pack.add_argument("--output", type=Path, required=True, help="Output .fpp file")
    p_pack.add_argument("--json", action="store_true", help="Output as JSON")
    p_pack.set_defaults(func=cmd_provider_pack)

    p_inspect = sub.add_parser("inspect", help="Inspect a .fpp provider package")
    p_inspect.add_argument("package", type=Path, help="Path to .fpp package")
    p_inspect.add_argument("--json", action="store_true", help="Output as JSON")
    p_inspect.add_argument(
        "--prompt-guard-model", type=Path, metavar="DIR",
        help="Enable advisory content checks with a local classifier",
    )
    p_inspect.add_argument(
        "--prompt-guard-threshold", type=float, default=0.5,
        help="Minimum warning score (0 to 1, default: 0.5)",
    )
    p_inspect.set_defaults(func=cmd_provider_inspect)

    p_view = sub.add_parser("package-view", help="Show full package view (inspect + validate + tests) as JSON")
    p_view.add_argument("package", type=Path, help="Path to .fpp package")
    p_view.add_argument("--json", action="store_true", help="Output as JSON")
    p_view.set_defaults(func=cmd_provider_package_view)

    p_edit = sub.add_parser("package-edit", help="Open a package as an editable rules document (JSON)")
    p_edit.add_argument("--policy-output", type=Path, required=True, help="New file for the editable TOML")
    p_edit.add_argument("package", type=Path)
    p_edit.set_defaults(func=cmd_provider_package_edit)

    p_copy = sub.add_parser("package-export", help="Export edited rules into a new package")
    p_copy.add_argument("package", type=Path)
    p_copy.add_argument("output", type=Path)
    p_copy.set_defaults(func=cmd_provider_package_export)


    p_validate = sub.add_parser("validate", help="Validate a .fpp provider package")
    p_validate.add_argument("package", type=Path, help="Path to .fpp package")
    p_validate.add_argument("--json", action="store_true", help="Output as JSON")
    p_validate.set_defaults(func=cmd_provider_validate)

    p_test = sub.add_parser("test", help="Run declarative tests from a .fpp provider package")
    p_test.add_argument("package", type=Path, help="Path to .fpp package")
    p_test.add_argument("--json", action="store_true", help="Output as JSON")
    p_test.set_defaults(func=cmd_provider_test)

    p_install = sub.add_parser("install", help="Install a validated .fpp provider package")
    p_install.add_argument("package", type=Path, help="Path to .fpp package")
    p_install.add_argument("--config-dir", type=Path, default=None, help="Forgepath config directory (default: XDG)")
    p_install.add_argument("--yes", action="store_true", help="Confirm install after showing changes")
    p_install.add_argument("--json", action="store_true", help="Output as JSON")
    p_install.set_defaults(func=cmd_provider_install)

    p_list = sub.add_parser("list", help="List installed provider packages")
    p_list.add_argument("--config-dir", type=Path, default=None, help="Forgepath config directory (default: XDG)")
    p_list.add_argument("--json", action="store_true", help="Output as JSON")
    p_list.set_defaults(func=cmd_provider_list)

    p_export = sub.add_parser("export", help="Export an installed provider package to .fpp")
    p_export.add_argument("provider", help="Installed provider id")
    p_export.add_argument("--output", type=Path, required=True, help="Output .fpp file")
    p_export.add_argument("--config-dir", type=Path, default=None, help="Forgepath config directory (default: XDG)")
    p_export.add_argument("--json", action="store_true", help="Output as JSON")
    p_export.set_defaults(func=cmd_provider_export)

    p_remove = sub.add_parser("remove", help="Remove an installed provider package (keeps backup)")
    p_remove.add_argument("provider", help="Installed provider id")
    p_remove.add_argument("--config-dir", type=Path, default=None, help="Forgepath config directory (default: XDG)")
    p_remove.add_argument("--json", action="store_true", help="Output as JSON")
    p_remove.set_defaults(func=cmd_provider_remove)

    p_rollback = sub.add_parser("rollback", help="Rollback an installed provider package to previous backup")
    p_rollback.add_argument("provider", help="Installed provider id")
    p_rollback.add_argument("--config-dir", type=Path, default=None, help="Forgepath config directory (default: XDG)")
    p_rollback.add_argument("--json", action="store_true", help="Output as JSON")
    p_rollback.set_defaults(func=cmd_provider_rollback)

    p_templates = sub.add_parser("templates", help="Show data-driven error rule templates (JSON)")
    p_templates.add_argument("--json", action="store_true", help="Output as JSON (default)")
    p_templates.set_defaults(func=cmd_provider_templates)



def _resolve(args: argparse.Namespace):
    repo = getattr(args, "repo", ".") or "."
    return resolve_config_path(getattr(args, "config", None), repo_path=Path(repo).resolve())


def _fetch_models(
    base_url: str,
    api_key: str,
    timeout: float,
    *,
    lan_allowlist: tuple[str, ...] = (),
    max_bytes: int = MAX_RESPONSE_BYTES,
) -> tuple[list[str] | None, str | None]:
    return fetch_model_ids(
        base_url,
        api_key,
        timeout,
        lan_allowlist=lan_allowlist,
        max_bytes=max_bytes,
    )




def _normalize_model_id(mid: str) -> str:
    return str(mid or "").strip()


def _model_in_list(configured: str, models: list[str]) -> bool:
    c = _normalize_model_id(configured)
    if not c:
        return True
    sset = set(models)
    if c in sset:
        return True
    if c.startswith("models/") and c.split("/", 1)[1] in sset:
        return True
    if f"models/{c}" in sset:
        return True
    return False


def _suggest_model(configured: str, models: list[str]) -> str | None:
    """Closest related listed model, falling back to the first listed id."""
    if not models:
        return None
    suggestion = suggest_available_model(configured, models)
    return suggestion or _first_listed_model(configured, models)


def _first_listed_model(configured: str, models: list[str]) -> str | None:
    if not models:
        return None
    # preserve models/ prefix style if configured used it
    use_prefix = _normalize_model_id(configured).startswith("models/")
    suggestion = models[0]
    if use_prefix:
        return suggestion if suggestion.startswith("models/") else f"models/{suggestion}"
    return suggestion.split("/", 1)[1] if suggestion.startswith("models/") else suggestion


_SUGGEST_MIN_CALLS = 5
_SUGGEST_MIN_SUCCESSES = 2


def _family_key(model: str) -> str:
    mid = _normalize_model_id(model)
    if "/" in mid:
        mid = mid.split("/", 1)[1]
    if ":" in mid:
        mid = mid.split(":", 1)[0]
    # strip common version/size suffixes lightly for family grouping
    for sep in ("-", "_"):
        parts = mid.split(sep)
        if len(parts) > 1 and parts[-1][:1].isdigit():
            mid = sep.join(parts[:-1])
    return mid.lower()


def _health_by_model(rows: list[ProviderHealthRow], provider: str) -> dict[str, ProviderHealthRow]:
    out: dict[str, ProviderHealthRow] = {}
    for r in rows:
        if r.provider == provider:
            out[r.model] = r
    return out


def _stats_by_model(rows, provider: str) -> dict[str, object]:
    out = {}
    for r in rows:
        if r.provider == provider:
            out[r.model] = r
    return out


def _is_quarantined(health: ProviderHealthRow | None, now: float) -> bool:
    if health is None:
        return False
    return float(getattr(health, "open_until", 0.0) or 0.0) > now


def _build_suggestions(
    *,
    provider: str,
    configured_model: str,
    available_models: list[str],
    all_stats: list,
    all_health: list[ProviderHealthRow],
    now: float,
    all_task_stats: list | None = None,
    task_class: str | None = None,
) -> dict[str, object]:
    stats_map = _stats_by_model(all_stats, provider)
    task_stats_map = {}
    for r in (all_task_stats or []):
        if getattr(r, "provider", None) == provider:
            task_stats_map[getattr(r, "model", "")] = r
    health_map = _health_by_model(all_health, provider)
    configured_family = _family_key(configured_model)
    configured_health = health_map.get(configured_model)
    configured_quarantined = _is_quarantined(configured_health, now)

    candidates = []
    for mid in available_models:
        norm = _normalize_model_id(mid)
        if not norm or norm == _normalize_model_id(configured_model):
            continue
        st = stats_map.get(norm)
        tst = task_stats_map.get(norm)
        # Prefer task-class-specific evidence when requested and available.
        evidence_stats = tst if (task_class and tst) else st
        evidence_label = "model_task_stats" if (task_class and tst) else ("model_stats" if st else None)
        h = health_map.get(norm)
        quarantined = _is_quarantined(h, now)
        calls = int(getattr(evidence_stats, "calls", 0) or 0) if evidence_stats else 0
        successes = int(getattr(evidence_stats, "successes", 0) or 0) if evidence_stats else 0
        errors = int(getattr(evidence_stats, "errors", 0) or 0) if evidence_stats else 0
        avg_latency = (
            float(getattr(evidence_stats, "total_latency_ms", 0.0) or 0.0) / int(getattr(evidence_stats, "latency_count", 0) or 1)
            if evidence_stats and int(getattr(evidence_stats, "latency_count", 0) or 0) > 0
            else None
        )
        success_rate = (successes / calls) if calls else None
        error_rate = (errors / calls) if calls else None
        family_match = _family_key(norm) == configured_family
        has_evidence = calls >= _SUGGEST_MIN_CALLS and successes >= _SUGGEST_MIN_SUCCESSES
        # Score: data-driven only; no data => low score but still visible as unknown.
        score = 0.0
        if success_rate is not None:
            score += success_rate * 100.0
        if error_rate is not None:
            score -= error_rate * 40.0
        if avg_latency is not None:
            score -= min(avg_latency / 1000.0, 20.0)
        if family_match:
            score += 15.0
        if quarantined:
            score -= 1000.0
        if not has_evidence:
            score -= 25.0
        if task_class and tst:
            score += 10.0  # small boost: evidence matches requested task class
        if task_class and not tst:
            score -= 5.0  # mild penalty: no task-class evidence for requested class
        confidence = "high" if has_evidence and not quarantined else ("low" if calls > 0 else "none")
        sources = ["models_endpoint"]
        if evidence_label:
            sources.append(evidence_label)
        if h:
            sources.append("provider_health")
        if task_class and tst and st and evidence_label != "model_stats":
            sources.append("model_stats")  # aggregate also available
        candidates.append({
            "model": norm,
            "task_class": task_class,
            "family_match": family_match,
            "quarantined": quarantined,
            "calls": calls,
            "successes": successes,
            "errors": errors,
            "success_rate": round(success_rate, 4) if success_rate is not None else None,
            "error_rate": round(error_rate, 4) if error_rate is not None else None,
            "avg_latency_ms": round(avg_latency, 2) if avg_latency is not None else None,
            "last_failure_class": getattr(evidence_stats, "last_failure_class", None) if evidence_stats else None,
            "last_error_code": getattr(evidence_stats, "last_error_code", None) if evidence_stats else None,
            "updated_at": getattr(evidence_stats, "updated_at", None) if evidence_stats else None,
            "score": round(score, 3),
            "confidence": confidence,
            "evidence_source": sources,
        })

    candidates.sort(key=lambda c: (c["quarantined"], -c["score"], c["avg_latency_ms"] if c["avg_latency_ms"] is not None else 10**9, c["model"]))
    top = candidates[0] if candidates else None
    suggested = None
    reason = None
    if top and not top["quarantined"]:
        # Data-driven selection: only suggest when we have evidence or it's the only available candidate.
        if top["confidence"] in {"high", "low"} or len(candidates) == 1:
            suggested = top["model"]
            if top["confidence"] == "high":
                reason = "best_evidence"
            elif top["confidence"] == "low":
                reason = "limited_evidence"
            else:
                reason = "single_available_candidate"
        else:
            reason = "insufficient_evidence"
    elif top and top["quarantined"]:
        reason = "all_candidates_quarantined"
    else:
        reason = "no_candidates"

    return {
        "configured_model_quarantined": configured_quarantined,
        "suggested_model": suggested,
        "suggestion_reason": reason,
        "suggestion_confidence": (top.get("confidence") if suggested and top else "none"),
        "candidates": candidates[:10],
    }


def _is_ci_env() -> bool:
    for k in ("CI", "GITHUB_ACTIONS", "GITLAB_CI", "BUILDKITE", "JENKINS_URL", "CIRCLECI", "TF_BUILD"):
        v = os.environ.get(k, "")
        if v and str(v).lower() not in {"0", "false", "no", ""}:
            return True
    return False


def _config_backup_path(config_path: Path) -> Path:
    backup_dir = Path.home() / ".config" / "forgepath" / "backup"
    backup_dir.mkdir(parents=True, exist_ok=True)
    ts = time.strftime("%Y%m%d-%H%M%S", time.localtime())
    candidate = backup_dir / f"{config_path.name}.{ts}.bak"
    i = 1
    while candidate.exists():
        candidate = backup_dir / f"{config_path.name}.{ts}-{i}.bak"
        i += 1
    return candidate


def _safe_patch_provider_model_toml(
    text: str, provider: str, old_model: str, new_model: str, *, pyproject: bool = False,
) -> tuple[str | None, str | None]:
    """Patch one provider model assignment and preserve the rest of the TOML text."""
    sections = ("tool", "forgepath", "providers", provider) if pyproject else ("providers", provider)
    key_patterns = []
    for key in sections:
        forms = [json.dumps(key, ensure_ascii=False)]
        if re.fullmatch(r"[A-Za-z0-9_-]+", key):
            forms.append(key)
        if "'" not in key:
            forms.append(f"'{key}'")
        key_patterns.append("(?:" + "|".join(re.escape(form) for form in forms) + ")")
    section_name = "[ \t]*\\.[ \t]*".join(key_patterns)
    header = re.compile(rf"(?m)^[ \t]*\[[ \t]*{section_name}[ \t]*\][ \t]*(?:#[^\r\n]*)?\r?$")
    headers = list(header.finditer(text))
    if len(headers) != 1:
        return None, f"Could not locate a unique provider table for {provider}."
    start = headers[0].end()
    next_header = re.search(r"(?m)^[ \t]*\[", text[start:])
    stop = start + next_header.start() if next_header else len(text)
    section = text[start:stop]
    line = re.compile(
        r"""(?m)^[ \t]*(?:model|"model"|'model')[ \t]*=[ \t]*"""
        r"""(?P<value>"(?:[^"\\\r\n]|\\[^\r\n])*"|'[^'\r\n]*')"""
        r"""[ \t]*(?:#[^\r\n]*)?\r?$"""
    )
    matches = [
        match for match in line.finditer(section)
        if tomllib.loads("model=" + match["value"])["model"].strip() == old_model
    ]
    if len(matches) != 1:
        return None, f"Could not locate a unique model assignment for {provider}."

    match = matches[0]
    value = json.dumps(new_model, ensure_ascii=False)
    if match["value"].startswith("'") and "'" not in new_model and new_model.isprintable():
        value = f"'{new_model}'"
    patched = text[:start + match.start("value")] + value + text[start + match.end("value"):]
    original = tomllib.loads(text)
    updated = tomllib.loads(patched)
    if pyproject:
        original = original["tool"]["forgepath"]
        updated = updated["tool"]["forgepath"]
    if (
        str(original["providers"][provider]["model"]).strip() != old_model
        or updated["providers"][provider]["model"] != new_model
    ):
        return None, f"Could not verify the updated model assignment for {provider}."
    return patched, None


def _auto_apply_guardrails(
    *,
    cfg: AgentConfig,
    args: argparse.Namespace,
    provider: str,
    configured_model: str,
    suggestion: dict[str, object],
    available_models: list[str],
    model_available: bool | None,
    configured_model_quarantined: bool,
) -> tuple[bool, str, dict[str, object]]:
    evidence: dict[str, object] = {
        "provider": provider,
        "configured_model": configured_model,
        "auto_sync_models": getattr(cfg, "auto_sync_models", "off"),
        "model_available": model_available,
        "configured_model_quarantined": configured_model_quarantined,
    }
    if str(getattr(cfg, "auto_sync_models", "off")).strip().lower() != "apply":
        return False, "auto_sync_models_not_apply", evidence
    if getattr(args, "json", False) and not getattr(args, "force_apply", False):
        return False, "json_requires_force_apply", evidence
    if _is_ci_env() and not getattr(args, "force_apply", False):
        return False, "ci_requires_force_apply", evidence
    if model_available is True and not configured_model_quarantined:
        return False, "configured_model_healthy", evidence

    suggested = str(suggestion.get("suggested_model") or "").strip()
    reason = str(suggestion.get("suggestion_reason") or "")
    confidence = str(suggestion.get("suggestion_confidence") or "")
    candidates = suggestion.get("candidates") or []
    top = candidates[0] if isinstance(candidates, list) and candidates else None
    evidence.update({
        "suggested_model": suggested,
        "suggestion_reason": reason,
        "suggestion_confidence": confidence,
        "candidate_count": len(candidates) if isinstance(candidates, list) else 0,
    })
    if not suggested or not top:
        return False, "no_data_backed_candidate", evidence
    if str(top.get("model") or "") != suggested:
        return False, "top_candidate_mismatch", evidence
    if top.get("quarantined"):
        return False, "candidate_quarantined", evidence
    if confidence != "high" or reason != "best_evidence":
        return False, "insufficient_confidence", evidence
    if not top.get("family_match"):
        return False, "family_mismatch", evidence
    if int(top.get("calls") or 0) < _SUGGEST_MIN_CALLS or int(top.get("successes") or 0) < _SUGGEST_MIN_SUCCESSES:
        return False, "insufficient_sample", evidence
    if suggested not in set(available_models):
        return False, "candidate_not_in_models_endpoint", evidence
    # Ambiguity guard: if second candidate is also high confidence and close score, do not auto-apply.
    if isinstance(candidates, list) and len(candidates) > 1:
        second = candidates[1]
        if not second.get("quarantined") and second.get("confidence") == "high":
            top_score = float(top.get("score") or 0.0)
            second_score = float(second.get("score") or 0.0)
            if top_score - second_score < 10.0:
                evidence["second_candidate"] = {"model": second.get("model"), "score": second_score, "confidence": second.get("confidence")}
                return False, "ambiguous_candidates", evidence
    evidence["selected_candidate"] = {
        "model": top.get("model"),
        "score": top.get("score"),
        "confidence": top.get("confidence"),
        "calls": top.get("calls"),
        "successes": top.get("successes"),
        "errors": top.get("errors"),
        "success_rate": top.get("success_rate"),
        "avg_latency_ms": top.get("avg_latency_ms"),
        "evidence_source": top.get("evidence_source"),
        "task_class": top.get("task_class"),
    }
    return True, "ok", evidence


def cmd_check(args: argparse.Namespace) -> int:
    resolved = _resolve(args)
    try:
        cfg = AgentConfig.load(resolved.path)
    except Exception as e:
        eprint(f"error: failed to load {resolved.path} ({resolved.source}): {e}")
        return EXIT_CONFIG

    do_apply = bool(getattr(args, "apply", False))
    do_suggest = bool(getattr(args, "suggest", False)) or do_apply
    db = None
    if str(getattr(cfg, "state_db_path", "") or "").strip() and (not getattr(args, "no_mark", False) or do_suggest):
        try:
            db = StateDB(cfg.state_db_path)
        except Exception as e:
            eprint(f"warning: could not open state db ({cfg.state_db_path}): {e}")
            db = None

    task_class = str(getattr(args, "task_class", "") or "").strip().lower() or os.environ.get("FORGEPATH_TASK_CLASS", "").strip().lower() or None
    all_stats = db.get_all_model_stats() if (db is not None and do_suggest) else []
    all_health = db.load_provider_health() if (db is not None and do_suggest) else []
    all_task_stats = (
        db.get_all_model_task_stats(task_class=task_class) if (db is not None and do_suggest and hasattr(db, "get_all_model_task_stats")) else []
    )
    results = []
    now = time.time()
    for name, p in (cfg.providers or {}).items():
        base_url = str(getattr(p, "base_url", "") or "").strip()
        model = str(getattr(p, "model", "") or "").strip()
        api_key_env = str(getattr(p, "api_key_env", "") or "").strip()
        api_key = os.environ.get(api_key_env, "").strip() if api_key_env else ""
        row = {
            "provider": name,
            "base_url": base_url,
            "configured_model": model,
            "api_key_env": api_key_env,
            "api_key_present": bool(api_key) if api_key_env else True,
        }
        if not base_url:
            row.update({"status": "error", "error": "missing base_url"})
            results.append(row)
            continue
        models, err = _fetch_models(
            base_url,
            api_key,
            float(getattr(args, "timeout", 15.0)),
            lan_allowlist=cfg.lan_allowlist,
            max_bytes=p.models_response_max_bytes,
        )
        if err is not None:
            row.update({"status": "error", "error": err, "models_count": None, "model_available": None})
            results.append(row)
            continue
        available = _model_in_list(model, models) if model else None
        row.update({
            "status": "ok",
            "models_count": len(models),
            "model_available": available,
            "sample_models": models[:20],
            "_available_models": models,
        })
        if do_suggest and model:
            suggestion = _build_suggestions(
                provider=name,
                configured_model=model,
                available_models=models,
                all_stats=all_stats,
                all_health=all_health,
                all_task_stats=all_task_stats,
                task_class=task_class,
                now=now,
            )
            row["suggestion"] = suggestion
        if available is False and db is not None and model and not getattr(args, "no_mark", False):
            try:
                db.save_provider_health(ProviderHealthRow(
                    provider=name,
                    model=model,
                    failures=121,
                    open_until=now + 365 * 24 * 3600,
                    half_open=False,
                    last_error_code="NOT_FOUND",
                    cooldown_level=10,
                    latency_ema_ms=0.0,
                    updated_at=now,
                ))
                row["marked_in_state_db"] = True
            except Exception as e:
                row["marked_in_state_db"] = False
                row["mark_error"] = str(e)
        results.append(row)

    apply_report: list[dict[str, object]] = []
    if do_apply:
        audit_log = audit_log_from_config(cfg)
        config_text = resolved.path.read_bytes().decode("utf-8")
        pending_text = config_text
        backup_path: Path | None = None
        for r in results:
            if r.get("status") != "ok" or not r.get("suggestion"):
                continue
            model = str(r.get("configured_model") or "")
            sug = r["suggestion"]
            ok, why, evidence = _auto_apply_guardrails(
                cfg=cfg,
                args=args,
                provider=str(r["provider"]),
                configured_model=model,
                suggestion=sug,
                available_models=r.get("_available_models") or r.get("sample_models") or [],
                model_available=r.get("model_available"),
                configured_model_quarantined=bool((sug or {}).get("configured_model_quarantined")),
            )
            rec: dict[str, object] = {
                "provider": r["provider"],
                "from": model,
                "to": sug.get("suggested_model"),
                "applied": False,
                "reason": why,
                "evidence": evidence,
            }
            if ok:
                new_model = str(sug.get("suggested_model") or "")
                patched, err = _safe_patch_provider_model_toml(
                    pending_text, str(r["provider"]), model, new_model,
                    pyproject=resolved.path.name == "pyproject.toml",
                )
                if err or patched is None:
                    rec["reason"] = "toml_patch_failed"
                    rec["patch_error"] = err
                    rec["applied"] = False
                    if audit_log:
                        audit_log.record(AuditEvent(
                            timestamp=now_iso(), request_id=get_request_id(), event_type="config_model_sync",
                            tool="providers_suggest_apply", outcome="error", source="providers_cli",
                            details={**rec, "config_path": str(resolved.path)},
                        ))
                    apply_report.append(rec)
                    r["apply"] = rec
                    continue
                # validate patched toml parses
                try:
                    tomllib.loads(patched)
                except Exception as e:
                    rec["reason"] = "toml_parse_after_patch_failed"
                    rec["patch_error"] = str(e)
                    if audit_log:
                        audit_log.record(AuditEvent(
                            timestamp=now_iso(), request_id=get_request_id(), event_type="config_model_sync",
                            tool="providers_suggest_apply", outcome="error", source="providers_cli",
                            details={**rec, "config_path": str(resolved.path)},
                        ))
                    apply_report.append(rec)
                    r["apply"] = rec
                    continue
                if backup_path is None:
                    backup_path = _config_backup_path(resolved.path)
                    backup_path.write_bytes(config_text.encode("utf-8"))
                write_config_text(resolved.path, patched)
                pending_text = patched
                rec["applied"] = True
                rec["reason"] = "applied_data_driven_1to1"
                rec["backup_path"] = str(backup_path)
                if audit_log:
                    audit_log.record(AuditEvent(
                        timestamp=now_iso(), request_id=get_request_id(), event_type="config_model_sync",
                        tool="providers_suggest_apply", outcome="success", source="providers_cli",
                        details={**rec, "config_path": str(resolved.path)},
                    ))
            else:
                if audit_log:
                    audit_log.record(AuditEvent(
                        timestamp=now_iso(), request_id=get_request_id(), event_type="config_model_sync",
                        tool="providers_suggest_apply", outcome="skipped", source="providers_cli",
                        details={**rec, "config_path": str(resolved.path)},
                    ))
            apply_report.append(rec)
            r["apply"] = rec

    for r in results:
        r.pop("_available_models", None)
    payload = {
        "config_path": str(resolved.path),
        "config_source": resolved.source,
        "suggest": do_suggest,
        "task_class": task_class,
        "apply": do_apply,
        "apply_report": apply_report,
        "results": results,
    }
    if getattr(args, "json", False):
        print_json(payload)
        return 0

    print(f"Config: {resolved.path} (source={resolved.source})")
    for r in results:
        prov = r["provider"]
        model = r.get("configured_model") or ""
        status = r.get("status")
        if status != "ok":
            print(scrub_cli_text(f"- {prov}: ERROR {r.get('error')}"))
            continue
        avail = r.get("model_available")
        mark = " [marked NOT_FOUND in state_db]" if r.get("marked_in_state_db") else ""
        if avail is True:
            print(f"- {prov}: OK model '{model}' available ({r.get('models_count')} models){mark}")
        elif avail is False:
            print(f"- {prov}: MISSING model '{model}' (provider returned {r.get('models_count')} models){mark}")
        else:
            print(f"- {prov}: OK ({r.get('models_count')} models), no configured model to check")
        sug = r.get("suggestion")
        if sug:
            suggested = sug.get("suggested_model")
            reason = sug.get("suggestion_reason")
            conf = sug.get("suggestion_confidence")
            quarantined = sug.get("configured_model_quarantined")
            if quarantined:
                print("  configured model is quarantined/cooldowned in state_db")
            if task_class:
                print(f"  task_class: {task_class}")
            if suggested:
                print(f"  suggest: {suggested} (reason={reason}, confidence={conf}, data-driven, no write)")
            else:
                print(f"  suggest: none (reason={reason}, confidence={conf})")
            for c in sug.get("candidates", [])[:3]:
                print(
                    "  candidate: {model} score={score} conf={confidence} calls={calls} ok={successes} err={errors} "
                    "success_rate={success_rate} avg_latency_ms={avg_latency_ms} quarantined={quarantined} family_match={family_match}".format(
                        **c
                    )
                )
            ar = r.get("apply")
            if ar:
                if ar.get("applied"):
                    print(f"  apply: APPLIED {ar.get('from')} -> {ar.get('to')} (reason={ar.get('reason')}, backup={ar.get('backup_path')})")
                else:
                    print(f"  apply: SKIPPED/FAILED {ar.get('from')} -> {ar.get('to')} (reason={ar.get('reason')})")
                    if ar.get("patch_error"):
                        print(scrub_cli_text(f"  apply_error: {ar.get('patch_error')}"))
            elif suggested and not getattr(args, "no_mark", False):
                print("  apply manually: review suggestion; automatic apply requires --apply and agent.auto_sync_models=apply")
    return 0


def cmd_sync(args: argparse.Namespace) -> int:
    resolved = _resolve(args)
    try:
        cfg = AgentConfig.load(resolved.path)
    except Exception as e:
        eprint(f"error: failed to load {resolved.path} ({resolved.source}): {e}")
        return EXIT_CONFIG

    db = None
    if not getattr(args, "no_mark", False) and str(getattr(cfg, "state_db_path", "") or "").strip():
        try:
            db = StateDB(cfg.state_db_path)
        except Exception as e:
            eprint(f"warning: could not open state db ({cfg.state_db_path}): {e}")
            db = None

    now = time.time()
    changes = []
    results = []
    for name, p in (cfg.providers or {}).items():
        base_url = str(getattr(p, "base_url", "") or "").strip()
        model = str(getattr(p, "model", "") or "").strip()
        api_key_env = str(getattr(p, "api_key_env", "") or "").strip()
        api_key = os.environ.get(api_key_env, "").strip() if api_key_env else ""
        row = {"provider": name, "configured_model": model}
        models, err = _fetch_models(
            base_url,
            api_key,
            float(getattr(args, "timeout", 15.0)),
            lan_allowlist=cfg.lan_allowlist,
            max_bytes=p.models_response_max_bytes,
        )
        if err is not None:
            row.update({"status": "error", "error": err})
            results.append(row)
            continue
        available = _model_in_list(model, models)
        row.update({"status": "ok", "model_available": available, "models_count": len(models)})
        if not available and model:
            suggested = _suggest_model(model, models)
            row["suggested_model"] = suggested
            if suggested:
                changes.append({"provider": name, "old": model, "new": suggested})
            if db is not None:
                try:
                    db.save_provider_health(ProviderHealthRow(
                        provider=name, model=model, failures=121, open_until=now + 365 * 24 * 3600,
                        half_open=False, last_error_code="NOT_FOUND", cooldown_level=10,
                        latency_ema_ms=0.0, updated_at=now,
                    ))
                    row["marked_in_state_db"] = True
                except Exception as e:
                    row["marked_in_state_db"] = False
                    row["mark_error"] = str(e)
        results.append(row)

    backup_path = None
    wrote = False
    if changes and getattr(args, "apply", False):
        backup_path = _config_backup_path(resolved.path)
        try:
            original = resolved.path.read_bytes()
            updated = original.decode("utf-8")
            for change in changes:
                patched, error = _safe_patch_provider_model_toml(
                    updated, change["provider"], change["old"], change["new"],
                    pyproject=resolved.path.name == "pyproject.toml",
                )
                if patched is None:
                    raise RuntimeError(error)
                updated = patched
            if resolved.path.read_bytes() != original:
                raise RuntimeError("Config changed during model sync")
            backup_path.write_bytes(original)
            write_config_text(resolved.path, updated)
            wrote = True
        except Exception as e:
            eprint(f"error: failed to write config: {e}")
            return EXIT_CONFIG

    payload = {
        "config_path": str(resolved.path),
        "config_source": resolved.source,
        "dry_run": not bool(getattr(args, "apply", False)),
        "changes": changes,
        "backup_path": str(backup_path) if backup_path else None,
        "wrote": wrote,
        "results": results,
    }
    if getattr(args, "json", False):
        print_json(payload)
        return 0

    print(f"Config: {resolved.path} (source={resolved.source})")
    if not changes:
        print("No configured model changes needed.")
    for c in changes:
        action = "APPLIED" if wrote else "DRY-RUN"
        print(f"- {action}: {c['provider']}.model {c['old']} -> {c['new']}")
    if wrote and backup_path:
        print(f"Backup: {backup_path}")
    elif changes and not wrote:
        print("Run with --apply to write changes (a timestamped backup will be created in ~/.config/forgepath/backup/).")
    for r in results:
        if r.get("status") == "error":
            print(scrub_cli_text(f"- {r['provider']}: ERROR {r.get('error')}"))
    return 0


def cmd_stats(args: argparse.Namespace) -> int:
    resolved = _resolve(args)
    try:
        cfg = AgentConfig.load(resolved.path)
    except Exception as e:
        eprint(f"error: failed to load {resolved.path} ({resolved.source}): {e}")
        return EXIT_CONFIG

    db_path = str(getattr(cfg, "state_db_path", "") or "").strip()
    if not db_path:
        msg = "state_db is not configured (agent.state_db). Stats are opt-in and unavailable."
        if getattr(args, "json", False):
            print_json({"config_path": str(resolved.path), "enabled": False, "error": msg, "stats": []})
        else:
            print(msg)
        return 0

    prov_filter = str(getattr(args, "provider", "") or "").strip()
    model_filter = str(getattr(args, "model", "") or "").strip()
    task_class_filter = str(getattr(args, "task_class", "") or "").strip().lower() or None
    try:
        db = StateDB(db_path)
        if task_class_filter:
            rows = db.get_all_model_task_stats(provider=prov_filter or None, model=model_filter or None, task_class=task_class_filter)
        else:
            rows = db.get_all_model_stats()
    except Exception as e:
        eprint(f"error: failed to read state db ({db_path}): {e}")
        return EXIT_CONFIG

    out = []
    for r in rows:
        if not task_class_filter:
            if prov_filter and r.provider != prov_filter:
                continue
            if model_filter and r.model != model_filter:
                continue
        avg_latency = (r.total_latency_ms / r.latency_count) if r.latency_count else None
        error_rate = (r.errors / r.calls) if r.calls else 0.0
        item = {
            "provider": r.provider,
            "model": r.model,
            "calls": r.calls,
            "successes": r.successes,
            "errors": r.errors,
            "error_rate": round(error_rate, 4),
            "avg_latency_ms": round(avg_latency, 2) if avg_latency is not None else None,
            "last_error_code": r.last_error_code,
            "last_failure_class": r.last_failure_class,
            "failure_class_counts": r.failure_class_counts or {},
            "updated_at": r.updated_at,
        }
        if task_class_filter:
            item["task_class"] = getattr(r, "task_class", task_class_filter)
        out.append(item)

    payload = {"config_path": str(resolved.path), "config_source": resolved.source, "state_db_path": db_path, "enabled": True, "task_class": task_class_filter, "stats": out}
    if getattr(args, "json", False):
        print_json(payload)
        return 0

    print(f"Config: {resolved.path} (source={resolved.source})")
    print(f"State DB: {db_path}")
    if task_class_filter:
        print(f"Task class: {task_class_filter}")
    if not out:
        print("No model stats recorded yet." if not task_class_filter else f"No model stats recorded yet for task_class={task_class_filter}.")
        return 0
    for s in out:
        tc = f" task_class={s['task_class']}" if s.get("task_class") else ""
        print(
            f"- {s['provider']}/{s['model']}{tc}: calls={s['calls']} ok={s['successes']} err={s['errors']} "
            f"error_rate={s['error_rate']} avg_latency_ms={s['avg_latency_ms']} "
            f"last_failure={s.get('last_failure_class') or s.get('last_error_code') or '-'}"
        )
        if s.get("failure_class_counts"):
            print(f"  failure_classes={json.dumps(s['failure_class_counts'], ensure_ascii=False, sort_keys=True)}")
    return 0


_QUOTA_METRICS = {
    "rps": ("requests", 1),
    "rpm": ("requests", 60),
    "rpd": ("requests", 86400),
    "tpm": ("tokens", 60),
    "tpd": ("tokens", 86400),
    "tokens_month": ("tokens_month", None),
    "itpm": ("input_tokens", 60),
    "otpm": ("output_tokens", 60),
}


def _read_quota_import(path: Path) -> list[QuotaLimitRow]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list) or not data:
        raise ValueError("Quota file must contain a non-empty JSON array")
    rows: list[QuotaLimitRow] = []
    seen: set[tuple] = set()
    for entry in data:
        if not isinstance(entry, dict):
            raise ValueError("Each quota entry must be a JSON object")
        required = [entry.get(field) for field in ("provider", "model", "scope", "scope_id")]
        if any(not isinstance(value, str) or not value.strip() for value in required):
            raise ValueError("Quota entries require provider, model, scope and scope_id")
        provider, model, scope, scope_id = (value.strip() for value in required)
        source = entry.get("source", "configuration")
        if source not in ("configuration", "console"):
            raise ValueError("Quota source must be configuration or console")
        observed_at = entry.get("observed_at")
        if observed_at is not None and (
            type(observed_at) not in (int, float) or not 0 <= observed_at < math.inf
        ):
            raise ValueError("Quota observed_at must be a Unix timestamp or null")
        limits = entry.get("limits")
        if not isinstance(limits, dict) or not limits:
            raise ValueError("Quota entries require a non-empty limits object")
        for metric, limit in limits.items():
            if metric not in _QUOTA_METRICS:
                raise ValueError(f"Unknown quota metric: {metric}")
            if type(limit) is not int or not 0 <= limit < 2**63:
                raise ValueError(f"Quota metric {metric} must be a non-negative integer")
            dimension, period = _QUOTA_METRICS[metric]
            key = (provider, model, scope, scope_id, dimension, period, source)
            if key in seen:
                raise ValueError(f"Duplicate quota metric: {provider}/{model}/{metric}")
            seen.add(key)
            rows.append(QuotaLimitRow(
                provider, model, scope, scope_id, dimension, period, limit, None, None,
                source, observed_at,
            ))
    return rows


def cmd_quality(args: argparse.Namespace) -> int:
    try:
        config = AgentConfig.load(_resolve(args).path)
        if not config.state_db_path:
            raise ValueError("state_db is not configured (agent.state_db)")
        rows = StateDB(config.state_db_path).load_model_quality(
            args.task_class.strip().lower(), args.mode,
        )
    except (OSError, ValueError, sqlite3.Error) as exc:
        eprint(f"error: could not read model quality: {exc}")
        return EXIT_CONFIG

    if args.json:
        print_json({
            "task_class": args.task_class,
            "mode": args.mode,
            "quality": [asdict(row) | {"score": row.score(args.mode)} for row in rows],
        })
        return 0
    if not rows:
        print("No evaluated candidates recorded.")
    for row in rows:
        print(f"{row.provider}/{row.model} {row.source}: {row.samples} samples, "
              f"reliability={row.reliability:.1%}, score={row.score(args.mode):.3f}")
    return 0


def cmd_quotas(args: argparse.Namespace) -> int:
    try:
        config = AgentConfig.load(_resolve(args).path)
        if not config.state_db_path:
            raise ValueError("state_db is not configured (agent.state_db)")
        imported = _read_quota_import(args.import_limits) if args.import_limits else []
        db = StateDB(config.state_db_path)
        changed = db.save_quota_limits(imported)
        rows = db.load_quota_limits(provider=args.provider, model=args.model)
    except (OSError, ValueError, RuntimeError, sqlite3.Error) as exc:
        eprint(f"error: could not access quota limits: {exc}")
        return EXIT_CONFIG

    if args.json:
        print_json(
            {"state_db_path": str(db.path), "updated": changed, "quotas": [asdict(row) for row in rows]}
        )
        return 0

    print(f"State DB: {db.path}")
    if args.import_limits:
        print(f"Updated quota limits: {changed}")
    if not rows:
        print("No quota limits recorded.")
    for row in rows:
        period = f"{row.period_seconds}s" if row.period_seconds is not None else "unknown"
        if row.dimension == "tokens_month":
            period = "month"
        limit = row.limit if row.limit is not None else "unknown"
        remaining = row.remaining if row.remaining is not None else "unknown"
        print(
            f"- {row.provider}/{row.model} {row.dimension}/{period} "
            f"limit={limit} remaining={remaining} scope={row.scope}/{row.scope_id} source={row.source}"
        )
    return 0


def cmd_probe(args: argparse.Namespace) -> int:
    from forgepath.core.provider_probe import ProbeOptions, probe_registry
    from forgepath.core.provider_registry import (
        ProviderRegistryError,
        load_builtin_registry,
        load_registry_data,
    )

    try:
        resolved = _resolve(args)
        cfg = AgentConfig.load(resolved.path)
    except Exception as e:
        eprint(f"error: failed to load config: {e}")
        return EXIT_CONFIG

    registry_mode = str(getattr(args, "registry", "builtin") or "builtin")
    registry_file = getattr(args, "registry_file", None)
    try:
        if registry_mode == "file":
            if registry_file is None:
                eprint("error: --registry file requires --registry-file")
                return EXIT_CONFIG
            registry = load_registry_data(Path(registry_file))
        else:
            registry = load_builtin_registry()
    except (OSError, ValueError, ProviderRegistryError) as e:
        eprint(f"error: could not load provider registry: {e}")
        return EXIT_CONFIG

    lan_allowlist = tuple(getattr(cfg, "lan_allowlist", ()) or ())
    options = ProbeOptions(
        timeout=float(getattr(args, "timeout", 15.0) or 15.0),
        max_bytes=int(getattr(args, "max_bytes", 262144) or 262144),
        chat_probe=bool(getattr(args, "chat_probe", False)),
        lan_allowlist=lan_allowlist,
    )
    provider_ids = [str(p).strip() for p in (getattr(args, "provider", None) or []) if str(p).strip()]
    try:
        report = probe_registry(registry, provider_ids=provider_ids or None, options=options)
    except Exception as e:
        eprint(f"error: probe failed: {scrub_cli_text(str(e))}")
        return EXIT_CONFIG

    export_dir = getattr(args, "export_limit_draft", None)
    if export_dir is not None:
        try:
            out_dir = Path(export_dir)
            out_dir.mkdir(parents=True, exist_ok=True)
            selected_ids = {str(r.get("id")) for r in report.get("results", [])}
            for entry in registry.providers:
                pid = str(entry.get("id", "")).strip()
                if selected_ids and pid not in selected_ids:
                    continue
                limits = entry.get("limits") or {}
                declared = limits.get("declared") if isinstance(limits.get("declared"), dict) else {}
                fname = str(limits.get("limit_file_name") or f"{pid}.json")
                draft = {
                    "schema_version": 1,
                    "provider": pid,
                    "draft": True,
                    "verified": False,
                    "source": "provider_registry_probe_draft",
                    "notes": "Draft only. Verify authoritative quota docs before use. Unknown values are null; declared values are unverified metadata.",
                    "declared": declared,
                    "default_tier": "default",
                    "tiers": {
                        "default": {
                            "rpm": declared.get("api_rpm"),
                            "rpd": None,
                            "tpm": None,
                            "tpd": None,
                            "concurrent_requests": None,
                            "shared_limits": {},
                            "models": {},
                            "model_overrides": {},
                        }
                    },
                }
                (out_dir / fname).write_text(json.dumps(draft, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        except OSError as e:
            eprint(f"error: could not write limit draft: {e}")
            return EXIT_CONFIG

    output = getattr(args, "output", None)
    if output is not None:
        try:
            Path(output).write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        except OSError as e:
            eprint(f"error: could not write report: {e}")
            return EXIT_CONFIG

    if getattr(args, "json", False):
        print_json(report)
        return 0

    print(f"Registry: {report.get('source')} ({report.get('count')} providers)")
    for row in report.get("results", []):
        pid = row.get("id")
        kind = row.get("kind")
        ok = row.get("ok")
        status = "ok" if ok else "fail"
        primary = row.get("models") or row.get("catalog") or {}
        reason = ""
        if isinstance(primary, dict):
            if primary.get("skipped"):
                status = "skip"
                reason = str(primary.get("reason") or "")
            elif primary.get("error"):
                err = primary.get("error") or {}
                reason = f"{err.get('kind')}:{err.get('status_code')}"
        print(f"- {pid} [{kind}] {status}{(' ' + reason) if reason else ''}")
        if isinstance(primary, dict) and primary.get("ok"):
            if "model_count" in primary:
                print(f"  models={primary.get('model_count')} sample={','.join((primary.get('models_sample') or [])[:3])}")
        chat = row.get("chat") or {}
        if isinstance(chat, dict):
            if chat.get("skipped"):
                print(f"  chat=skip:{chat.get('reason')}")
            elif chat.get("ok") is True:
                print(f"  chat=ok model={chat.get('model')}")
            elif chat.get("ok") is False:
                err = chat.get("error") or {}
                print(f"  chat=fail {err.get('kind')}:{err.get('status_code')}")
    if output is not None:
        print(f"Report written: {output}")
    return 0


def _provider_config_dir(args: argparse.Namespace) -> Path | None:
    value = getattr(args, "config_dir", None)
    return Path(value) if value else None


def cmd_provider_pack(args: argparse.Namespace) -> int:
    from forgepath.core.provider_packages import PackageError, pack_provider_package
    try:
        result = pack_provider_package(args.source, args.output)
    except PackageError as exc:
        eprint(f"error: {exc}")
        return 2
    if args.json:
        print_json(result)
    else:
        print(f"Packed {result['provider_id']} {result['version']} -> {result['output']}")
    return 0


def cmd_provider_inspect(args: argparse.Namespace) -> int:
    from forgepath.core.provider_packages import (
        PackageError,
        inspect_package,
        inspect_package_content,
    )

    report = None
    model = getattr(args, "prompt_guard_model", None)
    threshold = getattr(args, "prompt_guard_threshold", 0.5)
    if not 0 <= threshold <= 1:
        eprint("error: --prompt-guard-threshold must be between 0 and 1")
        return 2
    try:
        if model is None:
            manifest = inspect_package(args.package)
        else:
            manifest, report = inspect_package_content(args.package, model, threshold)
    except PackageError as exc:
        eprint(f"error: {exc}")
        return 2
    result = {
        "provider_id": manifest.provider_id,
        "version": manifest.version,
        "name": manifest.name,
        "main_file": manifest.main_file,
        "files": list(manifest.files),
        "has_checksums": bool(manifest.checksums),
    }
    if report is not None:
        result["content_check"] = report
    if args.json:
        print_json(result)
    else:
        print(f"{manifest.provider_id} {manifest.version}")
        print(f"main: {manifest.main_file}")
        for name in manifest.files:
            print(f" - {name}")
        if report is not None:
            status = report["status"]
            checked = report["files_checked"]
            total = report["files_total"]
            warnings = report["warnings"]
            print(f"Content check: {status} ({checked}/{total} files, {len(warnings)} warnings)")
            for warning in warnings:
                location = warning.get("field")
                if location is None:
                    location = f"lines {warning['line_start']}-{warning['line_end']}"
                role = " (test data)" if warning["role"] == "test_data" else ""
                print(f"Warning: {warning['file']} {location!r}{role}, score {warning['score']:.3f}")
            for issue in report["issues"]:
                print(f"  {issue.get('file', 'Classifier')}: {issue['reason']}")
    return 0


def cmd_provider_package_view(args: argparse.Namespace) -> int:
    from forgepath.core.provider_package_api import package_view
    from forgepath.core.provider_packages import PackageError
    try:
        result = package_view(args.package)
    except PackageError as exc:
        eprint(f"error: {exc}")
        return 2
    if args.json:
        print_json(result)
    else:
        print(f"{result['provider_id']} {result['version']} ({result['name']})")
        print(f"main: {result['main_file']}")
        for name in result.get("files", []):
            print(f" - {name}")
        val = result.get("validation", {})
        print(f"validation: {'ok' if val.get('ok') else 'invalid'}")
        tests = result.get("tests", {})
        print(f"tests: {tests.get('passed', 0)}/{tests.get('total', 0)}")
    return 0


def cmd_provider_validate(args: argparse.Namespace) -> int:
    from forgepath.core.provider_packages import PackageError, validate_package
    try:
        result = validate_package(args.package)
    except PackageError as exc:
        eprint(f"error: {exc}")
        return 2
    if args.json:
        print_json(result)
    else:
        status = "OK" if result["ok"] else "INVALID"
        print(f"{status} {result['provider_id']} {result['version']}")
        for err in result.get("errors", []):
            print(f"ERROR: {err}")
        for warn in result.get("warnings", []):
            print(f"WARN: {warn}")
    return 0 if result["ok"] else 2


def cmd_provider_test(args: argparse.Namespace) -> int:
    from forgepath.core.provider_packages import PackageError, run_package_tests
    try:
        result = run_package_tests(args.package)
    except PackageError as exc:
        eprint(f"error: {exc}")
        return 2
    if args.json:
        print_json(result)
    else:
        status = "OK" if result["ok"] else "FAILED"
        print(f"{status} {result['provider_id']} {result['version']} ({len(result.get('cases', []))} cases)")
        for err in result.get("errors", []):
            print(f"ERROR: {err}")
        for warn in result.get("warnings", []):
            print(f"WARN: {warn}")
    return 0 if result["ok"] else 2


def _network_change_warnings(main_meta: dict) -> list[str]:
    warnings = []
    for key in ("base_url", "models_addr", "models_url", "auth_header", "api_key_env"):
        value = main_meta.get("provider", {}).get(key) if isinstance(main_meta.get("provider"), dict) else None
        if value:
            warnings.append(f"provider.{key}={value}")
    selection = main_meta.get("template_selection")
    if isinstance(selection, dict):
        for key, value in selection.items():
            if isinstance(value, str):
                warnings.append(f"template_selection.{key}={value}")
    return warnings


def cmd_provider_install(args: argparse.Namespace) -> int:
    from forgepath.core.provider_packages import (
        PackageError,
        inspect_package,
        install_provider_package,
        validate_package,
    )
    try:
        validation = validate_package(args.package)
        manifest = inspect_package(args.package)
    except PackageError as exc:
        eprint(f"error: {exc}")
        return 2
    if not validation["ok"]:
        if args.json:
            print_json(validation)
        else:
            eprint("error: package validation failed")
            for err in validation.get("errors", []):
                eprint(f"  - {err}")
        return 2
    # Show changes/warnings and require confirmation unless --yes
    from forgepath.core.provider_packages import _load_toml_bytes, _read_zip_members
    members = _read_zip_members(args.package)
    main_meta = _load_toml_bytes(members[manifest.main_file], manifest.main_file)
    warnings = _network_change_warnings(main_meta)
    if not args.yes:
        if args.json:
            print_json({"ok": False, "requires_confirmation": True, "provider_id": manifest.provider_id, "version": manifest.version, "warnings": warnings, "validation": validation})
        else:
            print(f"Install {manifest.provider_id} {manifest.version}")
            for w in warnings:
                print(f" - {w}")
            print("Re-run with --yes to apply.")
        return 2
    try:
        result = install_provider_package(args.package, config_dir=_provider_config_dir(args), force=True)
    except PackageError as exc:
        eprint(f"error: {exc}")
        return 2
    if args.json:
        print_json(result)
    else:
        print(f"Installed {result['provider_id']} {result['version']} -> {result['path']}")
        if result.get("backup"):
            print(f"Backup: {result['backup']}")
    return 0


def cmd_provider_list(args: argparse.Namespace) -> int:
    from forgepath.core.provider_packages import list_installed_packages
    items = list_installed_packages(config_dir=_provider_config_dir(args))
    if args.json:
        print_json({"providers": items})
    else:
        if not items:
            print("No installed provider packages.")
        for item in items:
            print(f"{item['provider_id']}\t{item.get('version') or '-'}\t{item.get('path')}")
    return 0


def cmd_provider_export(args: argparse.Namespace) -> int:
    from forgepath.core.provider_packages import PackageError, export_provider_package
    try:
        result = export_provider_package(args.provider, args.output, config_dir=_provider_config_dir(args))
    except PackageError as exc:
        eprint(f"error: {exc}")
        return 2
    if args.json:
        print_json(result)
    else:
        print(f"Exported {result['provider_id']} {result['version']} -> {result['output']}")
    return 0


def cmd_provider_remove(args: argparse.Namespace) -> int:
    from forgepath.core.provider_packages import PackageError, remove_provider_package
    try:
        result = remove_provider_package(args.provider, config_dir=_provider_config_dir(args))
    except PackageError as exc:
        eprint(f"error: {exc}")
        return 2
    if args.json:
        print_json(result)
    else:
        print(f"Removed {result['provider_id']}. Backup: {result['backup']}")
    return 0


def cmd_provider_rollback(args: argparse.Namespace) -> int:
    from forgepath.core.provider_packages import PackageError, rollback_provider_package
    try:
        result = rollback_provider_package(args.provider, config_dir=_provider_config_dir(args))
    except PackageError as exc:
        eprint(f"error: {exc}")
        return 2
    if args.json:
        print_json(result)
    else:
        print(f"Rolled back {result['provider_id']} from {result['restored_from']}")
    return 0

def cmd_provider_templates(args: argparse.Namespace) -> int:
    from forgepath.core.provider_package_api import load_rule_templates
    data = load_rule_templates()
    if getattr(args, "json", True):
        print_json(data)
    else:
        for item in data.get("templates", []):
            print(f"{item.get('id')}\t{item.get('label')}")
    return 0


def cmd_provider_package_edit(args: argparse.Namespace) -> int:
    from forgepath.core.provider_package_api import import_editor_package

    try:
        result = import_editor_package(args.package)
        with args.policy_output.open("x", encoding="utf-8") as policy:
            policy.write(result.pop("policy_toml"))
    except (ValueError, OSError) as exc:
        eprint(f"error: {exc}")
        return 2
    print_json(result)
    return 0


def cmd_provider_package_export(args: argparse.Namespace) -> int:
    import sys

    from forgepath.core.provider_package_api import export_editor_package
    from forgepath.core.provider_packages import MAX_FILE_BYTES

    try:
        payload = sys.stdin.buffer.read(8 * MAX_FILE_BYTES + 1)
        if len(payload) > 8 * MAX_FILE_BYTES:
            raise ValueError("Package editor request is too large")
        request = json.loads(payload)
        if not isinstance(request, dict) or not all(
            isinstance(request.get(key), str) for key in ("policy_toml", "revision")
        ):
            raise ValueError("Expected policy_toml and revision strings")
        result = export_editor_package(args.package, args.output, request["policy_toml"], request["revision"])
    except (ValueError, OSError) as exc:
        eprint(f"error: {exc}")
        return 2
    print_json(result)
    return 0
