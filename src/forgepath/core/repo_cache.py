from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any

CACHE_VERSION = 1


def _cache_root() -> Path:
    base = os.environ.get("XDG_CACHE_HOME")
    root = Path(base) if base else (Path.home() / ".cache")
    return root / "forgepath" / "repo_cache"


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", errors="ignore")).hexdigest()


def cache_get(namespace: str, key: str) -> Any | None:
    path = _cache_root() / namespace / f"{key}.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(data, dict) or data.get("v") != CACHE_VERSION:
        return None
    return data.get("payload")


def cache_set(namespace: str, key: str, payload: Any) -> None:
    path = _cache_root() / namespace / f"{key}.json"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"v": CACHE_VERSION, "payload": payload}, ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)
    except Exception:
        # Cache is best-effort.
        return


def fingerprint_for_files(items: list[tuple[str, int, int]]) -> str:
    """items: (relative_path, size, mtime_ns)."""
    h = hashlib.sha256()
    for rel, size, mtime_ns in items:
        h.update(rel.encode("utf-8", errors="ignore"))
        h.update(b"\0")
        h.update(str(size).encode())
        h.update(b"\0")
        h.update(str(mtime_ns).encode())
        h.update(b"\n")
    return h.hexdigest()
