"""Provider model discovery and model-sync suggestions.

Used by the router (``model_sync_suggestion`` trace events) and the
``providers`` CLI when the configured model is missing from the provider's
``/models`` listing. Discovery is read-only and never writes config.
"""

from __future__ import annotations

import json
import urllib.request
from typing import Any

from .utils import (
    SafeHTTPError,
    is_allowed_local_url,
    is_safe_url,
    safe_local_urlopen,
    safe_urlopen,
)
from .utils.safe_http_common import MAX_RESPONSE_BYTES, read_limited_response
from .utils.safe_local_http import model_local_http_options

MODELS_PREFIX = "models/"


def fetch_model_ids(
    base_url: str,
    api_key: str = "",
    timeout: float = 5.0,
    *,
    lan_allowlist: tuple[str, ...] = (),
    max_bytes: int = MAX_RESPONSE_BYTES,
) -> tuple[list[str] | None, str | None]:
    """GET ``<base_url>/models`` and return ``(model_ids, error)``."""
    url = base_url.rstrip("/") + "/models"
    headers = {
        "Accept": "application/json",
        "User-Agent": "forgepath/model-sync",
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
        if e.status_code is not None:
            return None, f"HTTP {e.status_code}"
        return None, str(e)
    except Exception as e:  # pragma: no cover - defensive transport handling
        return None, str(e)
    try:
        obj: Any = json.loads(raw)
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
        elif isinstance(item, str) and item.strip():
            ids.append(item.strip())
    # stable de-dupe
    seen: set[str] = set()
    out: list[str] = []
    for mid in ids:
        if mid not in seen:
            seen.add(mid)
            out.append(mid)
    return out, None


def _split_prefix(mid: str) -> tuple[str, str]:
    """Return ``(prefix, bare_id)``; prefix keeps a provider's ``models/`` style."""
    text = str(mid or "").strip()
    if text.startswith(MODELS_PREFIX):
        return MODELS_PREFIX, text[len(MODELS_PREFIX):]
    return "", text


def _model_family(mid: str) -> str:
    bare = _split_prefix(mid)[1].rsplit("/", 1)[-1]
    return bare.split(":", 1)[0].lower()


def _model_tag(mid: str) -> str:
    bare = _split_prefix(mid)[1].rsplit("/", 1)[-1]
    return bare.split(":", 1)[1].lower() if ":" in bare else ""


def model_in_list(configured: str, models: list[str]) -> bool:
    """Style-agnostic membership check (``models/`` prefix aware)."""
    want = str(configured or "").strip()
    if not want:
        return True
    candidates = {str(m).strip() for m in models if str(m).strip()}
    if want in candidates:
        return True
    _, bare = _split_prefix(want)
    if bare in candidates or MODELS_PREFIX + bare in candidates:
        return True
    return False


def suggest_available_model(configured: str, available: list[str]) -> str | None:
    """Pick the closest listed model for a missing ``configured`` id.

    Prefers the same model family (name before the ``:tag``), then a related
    family, and finally a matching tag. Returns ``None`` when the configured
    model is present or nothing in the listing is clearly related.
    """
    ids = [str(m).strip() for m in available if str(m).strip()]
    if not ids:
        return None
    want = str(configured or "").strip()
    if not want:
        return None
    if model_in_list(want, ids):
        return None
    want_prefix, want_bare = _split_prefix(want)
    want_family = _model_family(want)
    want_tag = _model_tag(want)

    def score(mid: str) -> tuple[int, int, int, int, str]:
        prefix, bare = _split_prefix(mid)
        family = _model_family(mid)
        tag = _model_tag(mid)
        same_family = int(bool(family) and family == want_family)
        related = int(
            bool(family)
            and bool(want_family)
            and (family.startswith(want_family) or want_family.startswith(family))
        )
        same_tag = int(bool(tag) and tag == want_tag)
        style = int(prefix == want_prefix)
        return (same_family, related, same_tag, style, bare.lower())

    ranked = sorted(ids, key=score, reverse=True)
    best = ranked[0]
    best_family, best_related = score(best)[0], score(best)[1]
    if not best_family and not best_related:
        return None
    return best
