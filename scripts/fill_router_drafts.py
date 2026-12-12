#!/usr/bin/env python3
"""Fill missing non-numeric fields in router draft TOML files.

Scans routers/*.toml (or given path) and adds only missing structural/text fields.
Does NOT invent numeric limits, model IDs, base URLs, API key env names, or timeouts.

Usage:
  python3 scripts/fill_router_drafts.py routers          # apply
  python3 scripts/fill_router_drafts.py routers --check  # dry-run
"""
from __future__ import annotations

import argparse
import json
import os
import re
import tomllib
import urllib.error
import urllib.request
from pathlib import Path


def has_key(text: str, table: str | None, key: str) -> bool:
    # crude but safe enough for top-level/provider/research simple keys
    if table is None:
        return re.search(rf'(?m)^{re.escape(key)}\s*=', text) is not None
    # look within [table] section until next [section]
    m = re.search(rf'(?ms)^\[{re.escape(table)}\]\s*$\n(.*?)(?=^\[|\Z)', text)
    if not m:
        return False
    block = m.group(1)
    return re.search(rf'(?m)^{re.escape(key)}\s*=', block) is not None


def insert_into_table(text: str, table: str, line: str) -> str:
    m = re.search(rf'(?m)^\[{re.escape(table)}\]\s*$', text)
    if not m:
        # append table
        sep = "" if text.endswith("\n") else "\n"
        return text + sep + f"\n[{table}]\n{line}\n"
    # insert after table header
    pos = m.end()
    return text[:pos] + "\n" + line + text[pos:]


def ensure_research_block(text: str) -> tuple[str, list[str]]:
    changes: list[str] = []
    if not re.search(r'(?m)^\[research\]\s*$', text):
        sep = "" if text.endswith("\n") else "\n"
        text = text + sep + "\n[research]\nstatus = \"draft\"\nchecked_on = \"\"\nnotes = \"\"\nsources = []\n"
        return text, ["research.status=draft", "research.checked_on", "research.notes", "research.sources=[]"]
    if not has_key(text, "research", "status"):
        text = insert_into_table(text, "research", 'status = "draft"')
        changes.append("research.status=draft")
    if not has_key(text, "research", "checked_on"):
        text = insert_into_table(text, "research", 'checked_on = ""')
        changes.append("research.checked_on")
    if not has_key(text, "research", "notes"):
        text = insert_into_table(text, "research", 'notes = ""')
        changes.append("research.notes")
    if not has_key(text, "research", "sources"):
        text = insert_into_table(text, "research", 'sources = []')
        changes.append("research.sources=[]")
    return text, changes


def fetch_models(data: dict, timeout: int = 20) -> tuple[list[str], str]:
    prov = data.get("provider") if isinstance(data.get("provider"), dict) else {}
    base_url = str(prov.get("base_url", "")).strip().rstrip("/")
    if not base_url:
        return [], ""
    models_path = str(prov.get("models_path", "") or prov.get("models_addr", "") or "/models").strip()
    # models_addr may be full URL
    if models_path.startswith("http://") or models_path.startswith("https://"):
        url = models_path
    else:
        url = f"{base_url}/{models_path.lstrip('/')}"
    key_env = str(prov.get("api_key_env", "")).strip()
    api_key = os.environ.get(key_env, "").strip() if key_env else ""
    auth = prov.get("auth") if isinstance(prov.get("auth"), dict) else {}
    header = str(auth.get("header") or "Authorization")
    scheme = str(auth.get("scheme") or "Bearer")
    headers = {"Accept": "application/json"}
    if api_key:
        headers[header] = f"{scheme} {api_key}".strip() if scheme else api_key
    req = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
    except Exception:
        return [], url
    try:
        parsed = json.loads(raw)
    except Exception:
        return [], url
    items = parsed.get("data", parsed) if isinstance(parsed, dict) else parsed
    out: list[str] = []
    if isinstance(items, list):
        for item in items:
            if isinstance(item, dict) and isinstance(item.get("id"), str):
                out.append(item["id"].strip())
            elif isinstance(item, str):
                out.append(item.strip())
    # de-dupe preserve order
    seen = set()
    res = []
    for m in out:
        if m and m not in seen:
            seen.add(m)
            res.append(m)
    return res, url


def insert_models(text: str, models: list[str]) -> str:
    if not models:
        return text
    block = "models = [\n" + "".join(f'  "{m}",\n' for m in models) + "]"
    if re.search(r'(?ms)^\[provider\]\s*$', text):
        # insert before next [provider.*] or [research] or end
        m = re.search(r'(?ms)(^\[provider\]\s*$\n.*?)(?=^\[(?:provider\.|research)\]|\Z)', text)
        if m:
            body = m.group(1)
            if re.search(r'(?m)^models\s*=', body):
                return text
            return text[:m.end()] + ("\n" if not body.endswith("\n") else "") + block + "\n" + text[m.end():]
    return text


def fill_text(path: Path, *, discover: bool = False, timeout: int = 20) -> tuple[str, list[str]]:
    text = path.read_text(encoding="utf-8")
    data = tomllib.loads(text)
    changes: list[str] = []

    if data.get("schema_version") != 1:
        # add after initial comments/blank lines
        lines = text.splitlines(keepends=True)
        i = 0
        while i < len(lines) and (lines[i].startswith("#") or lines[i].strip() == ""):
            i += 1
        insert = "schema_version = 1\n\n" if i == 0 else "schema_version = 1\n"
        text = "".join(lines[:i]) + insert + ("".join(lines[i:]) if lines[i:] else "")
        changes.append("schema_version=1")
        data = tomllib.loads(text)

    provider = data.get("provider") if isinstance(data.get("provider"), dict) else {}
    file_id = path.stem
    if not str(provider.get("id", "")).strip():
        val = str(provider.get("name", "")).strip() or file_id
        text = insert_into_table(text, "provider", f'id = "{val}"')
        changes.append(f"provider.id={val}")
        data = tomllib.loads(text)
        provider = data.get("provider") if isinstance(data.get("provider"), dict) else {}
    if not str(provider.get("name", "")).strip():
        val = str(provider.get("id", "")).strip() or file_id
        text = insert_into_table(text, "provider", f'name = "{val}"')
        changes.append(f"provider.name={val}")
        data = tomllib.loads(text)

    # Safe structural defaults for clearly OpenAI-compatible drafts.
    protocol = str(provider.get("protocol", "")).strip()
    if protocol == "openai_chat_completions":
        if not str(provider.get("chat_path", "")).strip():
            text = insert_into_table(text, "provider", 'chat_path = "/chat/completions"')
            changes.append("provider.chat_path=/chat/completions")
            data = tomllib.loads(text)
            provider = data.get("provider") if isinstance(data.get("provider"), dict) else {}
        if str(provider.get("base_url", "")).strip() and not str(provider.get("models_path", "")).strip() and not str(provider.get("models_addr", "")).strip():
            text = insert_into_table(text, "provider", 'models_path = "/models"')
            changes.append("provider.models_path=/models")
            data = tomllib.loads(text)
            provider = data.get("provider") if isinstance(data.get("provider"), dict) else {}

    if discover:
        models, models_url = fetch_models(tomllib.loads(text), timeout=timeout)
        provider_now = tomllib.loads(text).get("provider") if isinstance(tomllib.loads(text).get("provider"), dict) else {}
        has_models = isinstance(provider_now.get("models"), list) and len(provider_now.get("models")) > 0
        if models and not has_models:
            text = insert_models(text, models)
            changes.append(f"provider.models discovered ({len(models)})")
            provider_now = tomllib.loads(text).get("provider") if isinstance(tomllib.loads(text).get("provider"), dict) else {}
        if models_url and str(provider_now.get("base_url", "")).strip() and not str(provider_now.get("models_addr", "")).strip() and not str(provider_now.get("models_path", "")).strip():
            text = insert_into_table(text, "provider", f'models_addr = "{models_url}"')
            changes.append("provider.models_addr")
        if models and models_url:
            # add discovered source if missing
            data_now = tomllib.loads(text)
            research = data_now.get("research") if isinstance(data_now.get("research"), dict) else {}
            sources = research.get("sources") if isinstance(research.get("sources"), list) else []
            if models_url not in sources:
                # append to TOML sources list via simple text insert when possible
                if re.search(r'(?m)^sources\s*=\s*\[', text):
                    if models_url not in text:
                        text = text.replace('sources = [', f'sources = [\n  "{models_url}",', 1)
                        changes.append("research.sources+discovered")
                elif re.search(r'(?m)^\[research\]\s*$', text):
                    text = insert_into_table(text, "research", f'sources = ["{models_url}"]')
                    changes.append("research.sources+discovered")

    text, rchanges = ensure_research_block(text)
    changes.extend(rchanges)
    # validate
    tomllib.loads(text)
    return text, changes


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("path", nargs="?", default="routers")
    ap.add_argument("--check", action="store_true", help="Dry-run: show what would change")
    ap.add_argument("--discover", action="store_true", help="Contact provider /models endpoint and fill missing model list when available")
    ap.add_argument("--timeout", type=int, default=20, help="HTTP timeout for --discover")
    args = ap.parse_args()

    root = Path(args.path)
    files = sorted([*root.glob("*.toml"), *root.glob("local/*.toml")]) if root.is_dir() else ([root] if root.is_file() else [])
    if not files:
        print(f"No TOML files found: {root}")
        return 2

    changed = 0
    for path in files:
        try:
            new_text, changes = fill_text(path, discover=args.discover, timeout=args.timeout)
        except Exception as e:
            print(f"[error] {path.name}: {e}")
            continue
        if not changes:
            continue
        changed += 1
        print(f"[{'would-fix' if args.check else 'fix'}] {path.name}: {', '.join(changes)}")
        if not args.check:
            path.write_text(new_text, encoding="utf-8")

    print(f"\n{'Would change' if args.check else 'Changed'} {changed}/{len(files)} files")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
