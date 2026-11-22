from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from coding_agent.core.config import AgentConfig, resolve_config_path
from coding_agent.core.state_db import ProviderHealthRow, StateDB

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


def _resolve(args: argparse.Namespace):
    repo = getattr(args, "repo", ".") or "."
    return resolve_config_path(getattr(args, "config", None), repo_path=Path(repo).resolve())


def _fetch_models(base_url: str, api_key: str, timeout: float) -> tuple[list[str] | None, str | None]:
    url = base_url.rstrip("/") + "/models"
    headers = {"Accept": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    req = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        body = ""
        try:
            body = e.read().decode("utf-8", errors="replace")[:200]
        except Exception:
            pass
        return None, f"HTTP {e.code}: {body or e.reason}"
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
        models, err = _fetch_models(base_url, api_key, float(getattr(args, "timeout", 15.0)))
        if err is not None:
            row.update({"status": "error", "error": err, "models_count": None, "model_available": None})
            results.append(row)
            continue
        available = model in models if model else None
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
