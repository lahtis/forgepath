"""Provider model discovery and model-sync suggestions.

Used by the router (``model_sync_suggestion`` trace events) and the
``providers`` CLI when the configured model is missing from the provider's
``/models`` listing. Discovery is read-only and never writes config.
"""

from __future__ import annotations

import json
import re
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


def _name_tokens(mid: str) -> list[str]:
    family = _model_family(mid)
    return [t for t in re.split(r"[^a-z0-9]+", family.lower()) if t]


def _brand(mid: str) -> str:
    toks = _name_tokens(mid)
    for t in toks:
        if not t.isdigit():
            return t
    return toks[0] if toks else ""


def _version_nums(mid: str) -> tuple[int, ...]:
    nums: list[int] = []
    for t in _name_tokens(mid):
        if t.isdigit():
            nums.append(int(t))
        elif re.fullmatch(r"\d+(?:\.\d+)+", t):
            nums.extend(int(p) for p in t.split("."))
    # also catch decimals embedded in family like "3.8"
    if not nums:
        for m in re.findall(r"\d+(?:\.\d+)?", _model_family(mid)):
            for p in m.split("."):
                if p.isdigit():
                    nums.append(int(p))
    return tuple(nums)


def _purpose_tokens(mid: str) -> set[str]:
    ignore = {"models", "model", "preview", "latest", "exp", "experimental", "beta"}
    toks = _name_tokens(mid)
    out: set[str] = set()
    for t in toks:
        if t in ignore or t.isdigit() or re.fullmatch(r"v\d+", t):
            continue
        # keep useful purpose words (flash/pro/lite/coder/mini/instruct/thinking etc.)
        out.add(t)
    brand = _brand(mid)
    out.discard(brand)
    return out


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
    family/versioned variant, and finally a matching tag. Returns ``None`` when
    the configured model is present or nothing in the listing is clearly related.
    """
    ids = [str(m).strip() for m in available if str(m).strip()]
    if not ids:
        return None
    want = str(configured or "").strip()
    if not want:
        return None
    if model_in_list(want, ids):
        return None
    want_prefix, _want_bare = _split_prefix(want)
    want_family = _model_family(want)
    want_tag = _model_tag(want)
    want_brand = _brand(want)
    want_version = _version_nums(want)
    want_major = want_version[:1]
    want_purpose = _purpose_tokens(want)

    def score(mid: str) -> tuple[int, int, int, int, int, int, int, int, str]:
        prefix, bare = _split_prefix(mid)
        family = _model_family(mid)
        tag = _model_tag(mid)
        same_family = int(bool(family) and family == want_family)
        related = int(
            bool(family)
            and bool(want_family)
            and (family.startswith(want_family) or want_family.startswith(family))
        )
        brand = _brand(mid)
        version = _version_nums(mid)
        major = version[:1]
        same_brand = int(bool(want_brand) and brand == want_brand)
        same_brand_major = int(same_brand and bool(want_major) and major == want_major)
        # Some providers expose versioned names without a parseable major in the
        # same position (or with extra tokens); keep a weaker same-brand signal.
        same_brand_any = int(same_brand)
        purpose = _purpose_tokens(mid)
        purpose_overlap = len(want_purpose & purpose) if want_purpose else 0
        version_distance = 0
        if want_version and version:
            # Prefer closer version numbers within same brand/major.
            size = max(len(want_version), len(version))
            w = list(want_version) + [0] * (size - len(want_version))
            v = list(version) + [0] * (size - len(version))
            version_distance = -sum(abs(a - b) for a, b in zip(w, v, strict=True))
        elif want_version and not version:
            # Unknown version is worse than a known close version.
            version_distance = -100
        same_tag = int(bool(tag) and tag == want_tag)
        style = int(prefix == want_prefix)
        return (
            same_family,
            related,
            same_brand_major,
            same_brand_any,
            int(purpose_overlap > 0),
            purpose_overlap,
            version_distance,
            same_tag + style,
            bare.lower(),
        )

    ranked = sorted(ids, key=score, reverse=True)
    best = ranked[0]
    best_score = score(best)
    same_family, related, same_brand_major, same_brand_any, has_purpose_overlap = (
        best_score[0], best_score[1], best_score[2], best_score[3], best_score[4],
    )
    # Accept a clearly related name, or same-brand+major+purpose (e.g. gemini-3.8-flash -> gemini-3.5-flash).
    # Avoid loose same-brand matches across different majors/purposes.
    if same_family or related or (same_brand_major and has_purpose_overlap):
        return best
    # Fallback: same brand with strong purpose overlap and no conflicting known major.
    if same_brand_any and has_purpose_overlap and not (want_major and _version_nums(best)[:1] and _version_nums(best)[:1] != want_major):
        return best
    return None
