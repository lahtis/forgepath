"""Generic, data-driven provider registry probing.

No provider-ID branching. Behavior is selected by registry `kind` handlers.
Uses Forgepath safe HTTP wrappers and redaction.
"""

from __future__ import annotations

import json
import os
import time
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from forgepath.core.redaction import scrub_secret_text
from forgepath.core.utils import (
    SafeHTTPError,
    is_allowed_local_url,
    is_safe_url,
    safe_local_urlopen,
    safe_urlopen,
)
from forgepath.core.utils.safe_http_common import (
    MAX_RESPONSE_BYTES,
    extract_rate_limit_headers,
    read_limited_response,
)
from forgepath.core.utils.safe_local_http import model_local_http_options

from .provider_registry import ProviderRegistry

_SAFE_RATE_HEADERS = {
    "retry-after",
    "x-ratelimit-limit",
    "x-ratelimit-remaining",
    "x-ratelimit-reset",
    "x-ratelimit-limit-requests",
    "x-ratelimit-remaining-requests",
    "x-ratelimit-limit-tokens",
    "x-ratelimit-remaining-tokens",
}


@dataclass(frozen=True)
class ProbeOptions:
    timeout: float = 15.0
    max_bytes: int = MAX_RESPONSE_BYTES
    chat_probe: bool = False
    lan_allowlist: tuple[str, ...] = ()
    api_key_override: str | None = None


def _scrub(value: Any) -> Any:
    if isinstance(value, str):
        return scrub_secret_text(value)
    if isinstance(value, list):
        return [_scrub(v) for v in value]
    if isinstance(value, dict):
        return {str(k): _scrub(v) for k, v in value.items()}
    return value


def _safe_headers(headers: dict[str, str] | None) -> dict[str, str]:
    out: dict[str, str] = {}
    for k, v in (headers or {}).items():
        lk = str(k).lower().strip()
        if lk in _SAFE_RATE_HEADERS:
            out[lk] = scrub_secret_text(str(v))
    return out


def _error_report(exc: Exception) -> dict[str, Any]:
    if isinstance(exc, SafeHTTPError):
        return {
            "ok": False,
            "error": {
                "kind": exc.kind,
                "status_code": exc.status_code,
                "message": scrub_secret_text(str(exc)),
                "retry_after_header": scrub_secret_text(exc.retry_after_header) if exc.retry_after_header else None,
                "rate_limit_headers": _safe_headers(exc.rate_limit_headers),
            },
        }
    return {
        "ok": False,
        "error": {
            "kind": "exception",
            "status_code": None,
            "message": scrub_secret_text(str(exc)),
        },
    }


def _resolve_api_key(entry: dict[str, Any], options: ProbeOptions) -> tuple[str | None, str | None]:
    if options.api_key_override:
        return options.api_key_override, None
    auth = ((entry.get("api") or {}).get("auth") or {})
    atype = str(auth.get("type", "none")).strip()
    if atype == "none":
        return "", None
    env = str(auth.get("env", "")).strip()
    if not env:
        return None, "missing_auth_env_name"
    value = os.environ.get(env, "").strip()
    if not value:
        return None, f"missing_env:{env}"
    return value, None


def _open_url(url: str, req: urllib.request.Request, *, kind: str, options: ProbeOptions):
    local_opts = model_local_http_options(url, options.lan_allowlist)
    if kind == "local_openai_compatible" or is_allowed_local_url(url, **local_opts):
        if not is_allowed_local_url(url, **local_opts):
            raise SafeHTTPError(f"Local URL not allowed: {url}", kind="security")
        return safe_local_urlopen(req, timeout=options.timeout, **local_opts)
    if is_safe_url(url):
        return safe_urlopen(req, timeout=options.timeout)
    raise SafeHTTPError(f"URL not allowed: {url}", kind="security")


def _read_json_response(resp, *, max_bytes: int) -> Any:
    raw = read_limited_response(resp, max_bytes).decode("utf-8", errors="replace")
    return json.loads(raw)


def _models_from_payload(payload: Any) -> list[str]:
    data = payload.get("data") if isinstance(payload, dict) else payload
    if not isinstance(data, list):
        return []
    ids: list[str] = []
    for item in data:
        if isinstance(item, dict):
            mid = item.get("id") or item.get("name")
            if isinstance(mid, str) and mid.strip():
                ids.append(mid.strip())
        elif isinstance(item, str) and item.strip():
            ids.append(item.strip())
    # stable de-dupe
    seen: set[str] = set()
    out: list[str] = []
    for mid in ids:
        if mid not in seen:
            seen.add(mid)
            out.append(mid)
    return out


def _probe_openai_models(entry: dict[str, Any], options: ProbeOptions) -> dict[str, Any]:
    api = entry.get("api") or {}
    base_url = str(api.get("base_url", "")).rstrip("/")
    models_path = str(api.get("models_path", "/models"))
    url = base_url + (models_path if models_path.startswith("/") else "/" + models_path)
    api_key, missing = _resolve_api_key(entry, options)
    if missing:
        return {"ok": False, "skipped": True, "reason": missing, "url": url}
    headers = {"Accept": "application/json", "User-Agent": "forgepath/provider-probe"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    req = urllib.request.Request(url, headers=headers, method="GET")
    t0 = time.perf_counter()
    with _open_url(url, req, kind=str(entry.get("kind")), options=options) as resp:
        payload = _read_json_response(resp, max_bytes=options.max_bytes)
        rate_headers = _safe_headers(extract_rate_limit_headers(getattr(resp, "headers", None)))
        status = getattr(resp, "status", 200)
    models = _models_from_payload(payload)
    return {
        "ok": True,
        "url": url,
        "status_code": status,
        "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
        "model_count": len(models),
        "models_sample": models[:20],
        "rate_limit_headers": rate_headers,
    }


def _probe_openai_chat(entry: dict[str, Any], options: ProbeOptions, *, model: str | None) -> dict[str, Any]:
    caps = entry.get("capabilities") or {}
    if not options.chat_probe:
        return {"ok": None, "skipped": True, "reason": "chat_probe_disabled"}
    if not caps.get("chat_probe") or not caps.get("chat_completions"):
        return {"ok": None, "skipped": True, "reason": "chat_probe_not_supported"}
    api = entry.get("api") or {}
    base_url = str(api.get("base_url", "")).rstrip("/")
    chat_path = str(api.get("chat_path", "/chat/completions"))
    url = base_url + (chat_path if chat_path.startswith("/") else "/" + chat_path)
    api_key, missing = _resolve_api_key(entry, options)
    if missing:
        return {"ok": False, "skipped": True, "reason": missing, "url": url}
    if not model:
        return {"ok": None, "skipped": True, "reason": "no_model_for_chat_probe", "url": url}
    body = json.dumps({
        "model": model,
        "messages": [{"role": "user", "content": "Reply with OK."}],
        "max_tokens": 1,
        "temperature": 0,
        "stream": False,
    }).encode("utf-8")
    headers = {
        "Accept": "application/json",
        "Content-Type": "application/json",
        "User-Agent": "forgepath/provider-probe",
    }
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    t0 = time.perf_counter()
    with _open_url(url, req, kind=str(entry.get("kind")), options=options) as resp:
        payload = _read_json_response(resp, max_bytes=options.max_bytes)
        rate_headers = _safe_headers(extract_rate_limit_headers(getattr(resp, "headers", None)))
        status = getattr(resp, "status", 200)
    # Minimal sanity only; do not include content in report.
    has_choices = isinstance(payload, dict) and isinstance(payload.get("choices"), list)
    return {
        "ok": bool(has_choices),
        "url": url,
        "status_code": status,
        "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
        "model": model,
        "rate_limit_headers": rate_headers,
        "response_shape_ok": has_choices,
    }


def _probe_catalog_list(entry: dict[str, Any], options: ProbeOptions) -> dict[str, Any]:
    api = entry.get("api") or {}
    url = str(api.get("catalog_url", "")).strip()
    if not url:
        return {"ok": False, "error": {"kind": "config", "status_code": None, "message": "missing catalog_url"}}
    headers = {"Accept": "application/json", "User-Agent": "forgepath/provider-probe"}
    req = urllib.request.Request(url, headers=headers, method="GET")
    t0 = time.perf_counter()
    with _open_url(url, req, kind=str(entry.get("kind")), options=options) as resp:
        payload = _read_json_response(resp, max_bytes=options.max_bytes)
        rate_headers = _safe_headers(extract_rate_limit_headers(getattr(resp, "headers", None)))
        status = getattr(resp, "status", 200)
    if not isinstance(payload, list):
        return {
            "ok": False,
            "url": url,
            "status_code": status,
            "error": {"kind": "invalid_response", "status_code": status, "message": "catalog root is not a list"},
        }
    ids: list[str] = []
    available = 0
    for item in payload:
        if isinstance(item, dict):
            mid = item.get("id") or item.get("name")
            if isinstance(mid, str) and mid.strip():
                ids.append(mid.strip())
            if item.get("available") is True:
                available += 1
    return {
        "ok": True,
        "url": url,
        "status_code": status,
        "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
        "model_count": len(ids),
        "available_count": available,
        "models_sample": ids[:20],
        "rate_limit_headers": rate_headers,
    }


def _handle_openai_compatible(entry: dict[str, Any], options: ProbeOptions) -> dict[str, Any]:
    report: dict[str, Any] = {"models": None, "chat": None}
    try:
        report["models"] = _probe_openai_models(entry, options)
    except Exception as exc:
        report["models"] = _error_report(exc)
    model = None
    models_report = report.get("models") or {}
    if isinstance(models_report, dict):
        sample = models_report.get("models_sample") or []
        if sample:
            model = str(sample[0])
    try:
        report["chat"] = _probe_openai_chat(entry, options, model=model)
    except Exception as exc:
        report["chat"] = _error_report(exc)
    return report


def _handle_catalog_list(entry: dict[str, Any], options: ProbeOptions) -> dict[str, Any]:
    report: dict[str, Any] = {"catalog": None, "chat": {"ok": None, "skipped": True, "reason": "not_applicable"}}
    try:
        report["catalog"] = _probe_catalog_list(entry, options)
    except Exception as exc:
        report["catalog"] = _error_report(exc)
    return report


HANDLERS: dict[str, Callable[[dict[str, Any], ProbeOptions], dict[str, Any]]] = {
    "openai_compatible": _handle_openai_compatible,
    "local_openai_compatible": _handle_openai_compatible,
    "catalog_list": _handle_catalog_list,
}


def probe_provider(entry: dict[str, Any], options: ProbeOptions | None = None) -> dict[str, Any]:
    opts = options or ProbeOptions()
    kind = str(entry.get("kind", "")).strip()
    handler = HANDLERS.get(kind)
    base: dict[str, Any] = {
        "id": entry.get("id"),
        "name": entry.get("name"),
        "kind": kind,
        "forgepath_status": entry.get("forgepath_status"),
        "verified": entry.get("verified"),
        "docs": _scrub(entry.get("docs") or {}),
    }
    if handler is None:
        base["ok"] = False
        base["error"] = {"kind": "unsupported_kind", "status_code": None, "message": f"No handler for kind {kind!r}"}
        return base
    details = handler(entry, opts)
    base.update(details)
    # overall ok: any primary probe ok and no primary probe hard fail; chat may be skipped.
    primary_keys = ["models", "catalog"]
    primary = [details[k] for k in primary_keys if k in details]
    ok = any(isinstance(p, dict) and p.get("ok") is True for p in primary)
    hard_fail = any(isinstance(p, dict) and p.get("ok") is False and not p.get("skipped") for p in primary)
    base["ok"] = bool(ok and not hard_fail)
    return base


def probe_registry(
    registry: ProviderRegistry,
    *,
    provider_ids: list[str] | None = None,
    options: ProbeOptions | None = None,
) -> dict[str, Any]:
    opts = options or ProbeOptions()
    selected = []
    wanted = {str(p).strip().lower() for p in (provider_ids or []) if str(p).strip()}
    for entry in registry.providers:
        pid = str(entry.get("id", "")).strip().lower()
        if wanted and pid not in wanted:
            continue
        selected.append(probe_provider(entry, opts))
    return {
        "schema_version": 1,
        "source": registry.source,
        "count": len(selected),
        "results": selected,
    }
