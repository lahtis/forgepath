from __future__ import annotations

from functools import lru_cache
from math import ceil
from typing import Any

# Heuristic-only estimates are intentionally conservative: under-estimating
# context causes hard model failures, while a small over-estimate only trims
# a bit more context. The tokenizer path returns the measured count instead.
HEURISTIC_SAFETY_MARGIN = 1.15
MIN_CHARS_PER_TOKEN = 2.2
MAX_CHARS_PER_TOKEN = 5.0


def _heuristic_estimate(text: str, *, model: str = "", provider: str = "") -> int:
    s = text or ""
    if not s:
        return 0
    # Rough provider/model-family heuristics (chars per token).
    m = (model or "").lower()
    p = (provider or "").lower()
    # Default is conservative for unknown models; known families can be narrower.
    cpt = 3.5
    if any(x in m for x in ("gpt", "o1", "o3", "o4")) or "openai" in p:
        cpt = 3.8
    elif "claude" in m or "anthropic" in p:
        cpt = 3.6
    elif "gemini" in m or "google" in p:
        cpt = 3.7
    elif any(x in m for x in ("qwen", "deepseek", "llama", "mistral")) or p in {"ollama", "ollama-local"}:
        cpt = 3.2
    # Code tends to tokenize denser.
    if "```" in s or "def " in s or "class " in s or '{"' in s:
        cpt -= 0.2
    # Non-ASCII text (e.g. Finnish äöå) is often split into smaller tokens.
    non_ascii = sum(1 for ch in s if ord(ch) > 127)
    if non_ascii:
        ratio = non_ascii / max(1, len(s))
        cpt -= min(0.6, 0.25 + ratio * 1.2)
    cpt = max(MIN_CHARS_PER_TOKEN, min(MAX_CHARS_PER_TOKEN, cpt))
    return max(1, ceil((len(s) / cpt) * HEURISTIC_SAFETY_MARGIN))


@lru_cache(maxsize=8)
def _get_tiktoken_encoding(model: str | None = None):
    try:
        import tiktoken  # type: ignore
    except Exception:
        return None
    if model:
        try:
            return tiktoken.encoding_for_model(model)
        except Exception:
            pass
    for name in ("o200k_base", "cl100k_base"):
        try:
            return tiktoken.get_encoding(name)
        except Exception:
            continue
    return None


def count_tokens(text: str, model: str | None = None) -> int:
    """Count tokens using tiktoken when available; fallback to code-safe heuristic."""
    s = text or ""
    if not s:
        return 0
    enc = _get_tiktoken_encoding(model)
    if enc is not None:
        try:
            return max(1, len(enc.encode(s, disallowed_special=())))
        except Exception:
            pass
    return max(1, (len(s) + 2) // 3)


def estimate_text_tokens(text: str, *, model: str = "", provider: str = "") -> int:
    s = text or ""
    if not s:
        return 0
    enc = _get_tiktoken_encoding(model or None)
    if enc is not None:
        try:
            return max(1, len(enc.encode(s, disallowed_special=())))
        except Exception:
            pass
    return _heuristic_estimate(s, model=model, provider=provider)


def estimate_messages_tokens(messages: list[dict[str, Any]], *, model: str = "", provider: str = "") -> int:
    total = 0
    for m in messages or []:
        total += 6  # message overhead
        content = m.get("content", "")
        if isinstance(content, str):
            total += estimate_text_tokens(content, model=model, provider=provider)
        else:
            total += estimate_text_tokens(str(content), model=model, provider=provider)
    return max(1, total)
