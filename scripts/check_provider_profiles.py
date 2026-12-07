#!/usr/bin/env python3
"""Standalone inventory/live-check for Forgepath router/provider TOML drafts.

No Forgepath package imports. Stdlib only.

Examples:
  python3 scripts/check_provider_profiles.py --inventory routers
  python3 scripts/check_provider_profiles.py --live routers --delay 0.5
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import time
import tomllib
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

RAW_LOG_DIR = Path("logs/provider-check/raw")
STATE_DIR = Path("logs/provider-check/state")


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def load_toml(path: Path) -> dict[str, Any]:
    with path.open("rb") as f:
        data = tomllib.load(f)
    return data if isinstance(data, dict) else {}


def get_provider_table(data: dict[str, Any]) -> dict[str, Any]:
    p = data.get("provider")
    if isinstance(p, dict):
        return p
    # runtime-style config: [providers.name]
    providers = data.get("providers")
    if isinstance(providers, dict) and len(providers) == 1:
        only = next(iter(providers.values()))
        if isinstance(only, dict):
            return only
    return {}


def as_str(v: Any) -> str:
    return v.strip() if isinstance(v, str) else ""


def as_str_list(v: Any) -> list[str]:
    if not isinstance(v, list):
        return []
    out: list[str] = []
    for item in v:
        if isinstance(item, str) and item.strip():
            out.append(item.strip())
    return out


def classify_response(status_code: int | None, body: str) -> tuple[str, int]:
    low = body.lower()
    # Try to detect structured provider code (e.g. Mistral 1910).
    code = None
    try:
        parsed = json.loads(body)
        if isinstance(parsed, dict):
            err = parsed.get("error")
            if isinstance(err, dict):
                raw = err.get("code", err.get("type"))
                if isinstance(raw, (str, int)) and str(raw).strip():
                    code = str(raw).strip()
            for k in ("code", "type"):
                if code is None and isinstance(parsed.get(k), (str, int)):
                    code = str(parsed[k]).strip()
    except Exception:
        pass

    if status_code == 403 and code == "1910":
        return "plan_required", 0
    billing_markers = (
        "credit card", "payment method", "billing", "add a card", "insufficient credits",
        "payment required", "luottokortti", "maksutapa",
    )
    if any(m in low for m in billing_markers):
        return "billing_required", 0
    region_markers = (
        "region", "country", "location", "not available in your", "unsupported country", "geo",
    )
    if any(m in low for m in region_markers):
        return "region_blocked", 0
    if status_code == 429 or "rate limit" in low or "too many requests" in low or "quota" in low:
        return "cooldown", 300
    if status_code in (401, 403):
        return "auth_error", 0
    if status_code == 0:
        return "transport_error", 60
    return "error", 60


def http_json_request(
    url: str, api_key: str, auth_header: str = "Authorization", auth_scheme: str = "Bearer",
    payload: dict | None = None, timeout: int = 20,
) -> tuple[int, str, float]:
    start = time.perf_counter()
    headers = {"Accept": "application/json"}
    if api_key:
        headers[auth_header] = f"{auth_scheme} {api_key}".strip() if auth_scheme else api_key
    data_bytes = None
    method = "GET"
    if payload is not None:
        method = "POST"
        headers["Content-Type"] = "application/json"
        data_bytes = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data_bytes, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return resp.status, raw, (time.perf_counter() - start) * 1000.0
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", errors="replace")
        return e.code, raw, (time.perf_counter() - start) * 1000.0
    except Exception as e:
        return 0, f"TRANSPORT_ERROR: {e!r}", (time.perf_counter() - start) * 1000.0


def write_raw_log(provider_id: str, step: str, code: int, elapsed_ms: float, body: str) -> str:
    RAW_LOG_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    safe = "".join(c if c.isalnum() or c in "._-" else "-" for c in provider_id) or "provider"
    log_path = RAW_LOG_DIR / f"{safe}_{step}_{ts}.txt"
    log_path.write_text(
        f"timestamp_utc: {utc_now()}\nprovider_id: {provider_id}\nstep: {step}\n"
        f"http_status: {code}\nelapsed_ms: {elapsed_ms:.1f}\n---\n{body}\n",
        encoding="utf-8",
    )
    return str(log_path)


def _row_from_provider(path: Path, pid: str, provider: dict[str, Any], *, name_fallback: str = "") -> dict[str, Any]:
    models = as_str_list(provider.get("models"))
    model = as_str(provider.get("model"))
    if model and model not in models:
        models = [model] + models
    base_url = as_str(provider.get("base_url"))
    key_env = as_str(provider.get("api_key_env"))
    auth = provider.get("auth") if isinstance(provider.get("auth"), dict) else {}
    return {
        "file": str(path),
        "provider_id": pid,
        "name": as_str(provider.get("name")) or name_fallback,
        "base_url": base_url,
        "protocol": as_str(provider.get("protocol")),
        "chat_path": as_str(provider.get("chat_path")) or "/chat/completions",
        "models_path": as_str(provider.get("models_path")) or "/models",
        "api_key_env": key_env,
        "auth_header": as_str(auth.get("header")) or "Authorization",
        "auth_scheme": as_str(auth.get("scheme")) or "Bearer",
        "model_count": len(models),
        "models": models,
        "has_key": bool(key_env and os.environ.get(key_env)),
        "status": "inventory",
    }


def inventory_rows(path: Path) -> list[dict[str, Any]]:
    data = load_toml(path)
    # Runtime config: [providers.<name>]
    providers = data.get("providers")
    if isinstance(providers, dict) and providers:
        rows: list[dict[str, Any]] = []
        for name, cfg in providers.items():
            if not isinstance(cfg, dict):
                continue
            rows.append(_row_from_provider(path, str(name), cfg, name_fallback=str(name)))
        if rows:
            return rows
    # Router draft: [provider]
    provider = get_provider_table(data)
    if provider:
        pid = as_str(provider.get("id")) or path.stem
        return [_row_from_provider(path, pid, provider)]
    return [{
        "file": str(path), "provider_id": path.stem, "name": "", "base_url": "", "protocol": "",
        "chat_path": "/chat/completions", "models_path": "/models", "api_key_env": "",
        "auth_header": "Authorization", "auth_scheme": "Bearer", "model_count": 0, "models": [],
        "has_key": False, "status": "misconfigured", "last_error": "No provider/providers table found",
    }]


def check_provider_live(row: dict[str, Any], timeout: int = 20) -> dict[str, Any]:
    state = dict(row)
    pid = str(row.get("provider_id") or "provider")
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    state_file = STATE_DIR / f"{''.join(c if c.isalnum() or c in '._-' else '-' for c in pid)}.json"

    key_env = as_str(row.get("api_key_env"))
    api_key = os.environ.get(key_env, "").strip() if key_env else ""
    if key_env and not api_key:
        state.update({"status": "missing_key", "checked_at": utc_now(), "last_error": f"Missing env: {key_env}"})
        state_file.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")
        return state
    if not row.get("base_url"):
        state.update({"status": "misconfigured", "checked_at": utc_now(), "last_error": "Missing base_url"})
        state_file.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")
        return state

    base_url = str(row["base_url"]).rstrip("/")
    models_path = str(row.get("models_path") or "/models")
    chat_path = str(row.get("chat_path") or "/chat/completions")
    auth_header = str(row.get("auth_header") or "Authorization")
    auth_scheme = str(row.get("auth_scheme") or "Bearer")

    remote_models: list[str] = []
    if models_path:
        code, body, ms = http_json_request(f"{base_url}/{models_path.lstrip('/')}", api_key, auth_header, auth_scheme, timeout=timeout)
        state["models_log"] = write_raw_log(pid, "models", code, ms, body)
        state["models_http_status"] = code
        if code == 200:
            try:
                parsed = json.loads(body)
                data_list = parsed.get("data", parsed) if isinstance(parsed, dict) else parsed
                if isinstance(data_list, list):
                    remote_models = [m["id"] for m in data_list if isinstance(m, dict) and isinstance(m.get("id"), str)]
            except Exception:
                pass
        elif code not in (0, 404):
            status_cls, _ = classify_response(code, body)
            if status_cls in ("billing_required", "region_blocked", "plan_required", "auth_error"):
                state.update({"status": status_cls, "checked_at": utc_now(), "http_status": code, "last_error": body[:300]})
                state_file.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")
                return state
    state["remote_models_count"] = len(remote_models)

    models = list(row.get("models") or [])
    test_model = None
    for m in models:
        if not remote_models or m in remote_models:
            test_model = m
            break
    if not test_model:
        test_model = remote_models[0] if remote_models else (models[0] if models else None)
    if not test_model:
        state.update({"status": "misconfigured", "checked_at": utc_now(), "last_error": "No model to test"})
        state_file.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")
        return state

    payload = {"model": test_model, "messages": [{"role": "user", "content": "ping"}], "max_tokens": 1, "temperature": 0}
    code, body, ms = http_json_request(f"{base_url}/{chat_path.lstrip('/')}", api_key, auth_header, auth_scheme, payload=payload, timeout=timeout)
    state["chat_log"] = write_raw_log(pid, "chat", code, ms, body)
    state.update({"tested_model": test_model, "http_status": code, "latency_ms": round(ms, 1), "checked_at": utc_now()})
    if 200 <= code < 300:
        state.update({"status": "ok", "last_error": ""})
    else:
        status_cls, cooldown = classify_response(code, body)
        state.update({"status": status_cls, "last_error": f"HTTP {code}: {body[:300]}", "cooldown_seconds": cooldown})
    state_file.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")
    return state


def write_reports(rows: list[dict[str, Any]], out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "providers.json").write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
    cols = ["provider_id", "status", "base_url", "api_key_env", "has_key", "model_count", "tested_model", "http_status", "latency_ms", "file", "last_error"]
    with (out_dir / "providers.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for row in rows:
            w.writerow({k: row.get(k, "") for k in cols})
    lines = ["# Provider profile inventory", "", f"- Generated: {utc_now()}", f"- Files: {len(rows)}", "", "| Provider | Status | Key env | Models | Base URL |", "|---|---|---|---:|---|"]
    for r in rows:
        lines.append(f"| {r.get('provider_id','')} | {r.get('status','')} | {r.get('api_key_env','')} | {r.get('model_count',0)} | {r.get('base_url','')} |")
    (out_dir / "providers.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("path", nargs="?", default="routers", help="Directory containing TOML files (default: routers)")
    ap.add_argument("--live", action="store_true", help="Run network checks (requires API keys in env)")
    ap.add_argument("--delay", type=float, default=0.2, help="Delay between live checks")
    ap.add_argument("--timeout", type=int, default=20, help="HTTP timeout seconds")
    ap.add_argument("--limit", type=int, default=0, help="Process only first N files (0=all)")
    ap.add_argument("--out", default="logs/provider-check", help="Output directory for reports")
    args = ap.parse_args()

    root = Path(args.path)
    files = sorted(root.glob("*.toml")) if root.is_dir() else ([root] if root.is_file() else [])
    if args.limit > 0:
        files = files[: args.limit]
    if not files:
        print(f"No TOML files found: {root}")
        return 2

    rows: list[dict[str, Any]] = []
    for i, path in enumerate(files):
        file_rows = inventory_rows(path)
        for row in file_rows:
            if args.live:
                row = check_provider_live(row, timeout=args.timeout)
            rows.append(row)
            print(f"[{row.get('status')}] {row.get('provider_id')} ({path.name})")
        if args.live and args.delay > 0 and i < len(files) - 1:
            time.sleep(args.delay)

    write_reports(rows, Path(args.out))
    print(f"\nWrote reports to {args.out}/ (providers.md, providers.json, providers.csv)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
