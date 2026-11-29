from __future__ import annotations

import argparse
import json
import math
import os
import sqlite3
import sys
import time
import tomllib
import urllib.request
from dataclasses import asdict
from pathlib import Path

from forgepath.core.config import AgentConfig, resolve_config_path, write_config_file
from forgepath.core.state_db import ProviderHealthRow, QuotaLimitRow, StateDB
from forgepath.core.utils import (
    SafeHTTPError,
    is_allowed_local_url,
    is_safe_url,
    safe_local_urlopen,
    safe_urlopen,
)
from forgepath.core.utils.safe_http_common import MAX_RESPONSE_BYTES, read_limited_response
from forgepath.core.utils.safe_local_http import model_local_http_options

from ._helpers import EXIT_CONFIG


def add_providers_parser(subparsers: argparse._SubParsersAction) -> None:
    p = subparsers.add_parser("providers", help="Check configured providers and models")
    sub = p.add_subparsers(dest="providers_command", required=True)

    p_check = sub.add_parser("check", help="Check provider /models endpoints against configured models")
    p_check.add_argument("--repo", type=str, default=".", help="Repository path for config resolution")
    p_check.add_argument("--config", type=str, default=None, help="Explicit config path")
    p_check.add_argument("--json", action="store_true", help="Output as JSON")
    p_check.add_argument("--no-mark", action="store_true", help="Do not mark missing models in state DB")
    p_check.add_argument("--timeout", type=float, default=15.0, help="HTTP timeout seconds")
    p_check.set_defaults(func=cmd_check)

    p_sync = sub.add_parser("sync", help="Sync configured provider models against live /models (dry-run by default)")
    p_sync.add_argument("--repo", type=str, default=".", help="Repository path for config resolution")
    p_sync.add_argument("--config", type=str, default=None, help="Explicit config path")
    p_sync.add_argument("--json", action="store_true", help="Output as JSON")
    p_sync.add_argument("--timeout", type=float, default=15.0, help="HTTP timeout seconds")
    p_sync.add_argument("--apply", action="store_true", help="Write changes to config.toml (creates .bak backup)")
    p_sync.add_argument("--no-mark", action="store_true", help="Do not mark missing models in state DB")
    p_sync.set_defaults(func=cmd_sync)

    p_stats = sub.add_parser("stats", help="Show local model quality stats from state_db (opt-in aggregates)")
    p_stats.add_argument("--repo", type=str, default=".", help="Repository path for config resolution")
    p_stats.add_argument("--config", type=str, default=None, help="Explicit config path")
    p_stats.add_argument("--json", action="store_true", help="Output as JSON")
    p_stats.add_argument("--provider", type=str, default=None, help="Filter by provider name")
    p_stats.add_argument("--model", type=str, default=None, help="Filter by model name")
    p_stats.set_defaults(func=cmd_stats)

    p_quotas = sub.add_parser("quotas", help="Read or import quota limits in the state database")
    p_quotas.add_argument("--repo", default=".", help="Repository path for config resolution")
    p_quotas.add_argument("--config", help="Explicit config path")
    p_quotas.add_argument("--import-limits", type=Path, metavar="FILE", help="Import baseline limits from JSON")
    p_quotas.add_argument("--provider", help="Filter output by provider name")
    p_quotas.add_argument("--model", help="Filter output by model name")
    p_quotas.add_argument("--json", action="store_true", help="Output as JSON")
    p_quotas.set_defaults(func=cmd_quotas)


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
    url = base_url.rstrip("/") + "/models"
    headers = {
        "Accept": "application/json",
        "User-Agent": "forgepath/providers-check",
    }
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    req = urllib.request.Request(url, headers=headers, method="GET")
    try:
        local_options = model_local_http_options(url, lan_allowlist)
        if is_allowed_local_url(url, **local_options):
            response = safe_local_urlopen(req, timeout=timeout, **local_options)
        elif is_safe_url(url):
            response = safe_urlopen(req, timeout=timeout)
        else:
            return None, f"URL not allowed: {url}"
        with response as resp:
            raw = read_limited_response(resp, max_bytes).decode("utf-8", errors="replace")
    except SafeHTTPError as e:
        if e.status_code is not None and e.response_body:
            return None, f"HTTP {e.status_code}: {e.response_body[:200]}"
        return None, str(e)
    except Exception as e:
        return None, str(e)
    try:
        obj = json.loads(raw)
    except Exception as e:
        return None, f"invalid JSON: {e}"
    data = obj.get("data") if isinstance(obj, dict) else obj
    if not isinstance(data, list):
        return None, "unexpected /models response shape"
    ids: list[str] = []
    for item in data:
        if isinstance(item, dict):
            mid = item.get("id") or item.get("name")
            if isinstance(mid, str) and mid.strip():
                ids.append(mid.strip())
        elif isinstance(item, str):
            ids.append(item.strip())
    return ids, None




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
    if not models:
        return None
    # preserve models/ prefix style if configured used it
    use_prefix = _normalize_model_id(configured).startswith("models/")
    suggestion = models[0]
    if use_prefix:
        return suggestion if suggestion.startswith("models/") else f"models/{suggestion}"
    return suggestion.split("/", 1)[1] if suggestion.startswith("models/") else suggestion

def cmd_check(args: argparse.Namespace) -> int:
    resolved = _resolve(args)
    try:
        cfg = AgentConfig.load(resolved.path)
    except Exception as e:
        print(f"error: failed to load {resolved.path} ({resolved.source}): {e}", file=sys.stderr)
        return EXIT_CONFIG

    db = None
    if not getattr(args, "no_mark", False) and str(getattr(cfg, "state_db_path", "") or "").strip():
        try:
            db = StateDB(cfg.state_db_path)
        except Exception as e:
            print(f"warning: could not open state db ({cfg.state_db_path}): {e}", file=sys.stderr)
            db = None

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
        })
        if available is False and db is not None and model:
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

    payload = {"config_path": str(resolved.path), "config_source": resolved.source, "results": results}
    if getattr(args, "json", False):
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    print(f"Config: {resolved.path} (source={resolved.source})")
    for r in results:
        prov = r["provider"]
        model = r.get("configured_model") or ""
        status = r.get("status")
        if status != "ok":
            print(f"- {prov}: ERROR {r.get('error')}")
            continue
        avail = r.get("model_available")
        mark = " [marked NOT_FOUND in state_db]" if r.get("marked_in_state_db") else ""
        if avail is True:
            print(f"- {prov}: OK model '{model}' available ({r.get('models_count')} models)")
        elif avail is False:
            print(f"- {prov}: MISSING model '{model}' (provider returned {r.get('models_count')} models){mark}")
        else:
            print(f"- {prov}: OK ({r.get('models_count')} models), no configured model to check")
    return 0


def cmd_sync(args: argparse.Namespace) -> int:
    resolved = _resolve(args)
    try:
        cfg = AgentConfig.load(resolved.path)
    except Exception as e:
        print(f"error: failed to load {resolved.path} ({resolved.source}): {e}", file=sys.stderr)
        return EXIT_CONFIG

    db = None
    if not getattr(args, "no_mark", False) and str(getattr(cfg, "state_db_path", "") or "").strip():
        try:
            db = StateDB(cfg.state_db_path)
        except Exception as e:
            print(f"warning: could not open state db ({cfg.state_db_path}): {e}", file=sys.stderr)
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
        backup_path = Path(str(resolved.path) + ".bak")
        try:
            original = resolved.path.read_bytes()
            data = tomllib.loads(original.decode("utf-8"))
            for change in changes:
                provider = data.get("providers", {}).get(change["provider"])
                if not isinstance(provider, dict) or str(provider.get("model", "")).strip() != change["old"]:
                    raise RuntimeError(f"Model for {change['provider']} changed during sync")
                provider["model"] = change["new"]
            backup_path.write_bytes(original)
            write_config_file(resolved.path, data)
            wrote = True
        except Exception as e:
            print(f"error: failed to write config: {e}", file=sys.stderr)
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
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    print(f"Config: {resolved.path} (source={resolved.source})")
    if not changes:
        print("No configured model changes needed.")
    for c in changes:
        action = "APPLIED" if wrote else "DRY-RUN"
        print(f"- {action}: {c['provider']}.model {c['old']} -> {c['new']}")
    if wrote and backup_path:
        print(f"Backup: {backup_path}")
        print("Note: config was rewritten with tomli-w; hand-written comments may be lost. Backup was created.")
    elif changes and not wrote:
        print("Run with --apply to write changes (a .bak backup will be created).")
    for r in results:
        if r.get("status") == "error":
            print(f"- {r['provider']}: ERROR {r.get('error')}")
    return 0


def cmd_stats(args: argparse.Namespace) -> int:
    resolved = _resolve(args)
    try:
        cfg = AgentConfig.load(resolved.path)
    except Exception as e:
        print(f"error: failed to load {resolved.path} ({resolved.source}): {e}", file=sys.stderr)
        return EXIT_CONFIG

    db_path = str(getattr(cfg, "state_db_path", "") or "").strip()
    if not db_path:
        msg = "state_db is not configured (agent.state_db). Stats are opt-in and unavailable."
        if getattr(args, "json", False):
            print(json.dumps({"config_path": str(resolved.path), "enabled": False, "error": msg, "stats": []}, ensure_ascii=False, indent=2))
        else:
            print(msg)
        return 0

    try:
        db = StateDB(db_path)
        rows = db.get_all_model_stats()
    except Exception as e:
        print(f"error: failed to read state db ({db_path}): {e}", file=sys.stderr)
        return EXIT_CONFIG

    prov_filter = str(getattr(args, "provider", "") or "").strip()
    model_filter = str(getattr(args, "model", "") or "").strip()
    out = []
    for r in rows:
        if prov_filter and r.provider != prov_filter:
            continue
        if model_filter and r.model != model_filter:
            continue
        avg_latency = (r.total_latency_ms / r.latency_count) if r.latency_count else None
        error_rate = (r.errors / r.calls) if r.calls else 0.0
        out.append({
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
        })

    payload = {"config_path": str(resolved.path), "config_source": resolved.source, "state_db_path": db_path, "enabled": True, "stats": out}
    if getattr(args, "json", False):
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    print(f"Config: {resolved.path} (source={resolved.source})")
    print(f"State DB: {db_path}")
    if not out:
        print("No model stats recorded yet.")
        return 0
    for s in out:
        print(
            f"- {s['provider']}/{s['model']}: calls={s['calls']} ok={s['successes']} err={s['errors']} "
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
        print(f"error: could not access quota limits: {exc}", file=sys.stderr)
        return EXIT_CONFIG

    if args.json:
        print(json.dumps(
            {"state_db_path": str(db.path), "updated": changed, "quotas": [asdict(row) for row in rows]},
            ensure_ascii=False, indent=2,
        ))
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
