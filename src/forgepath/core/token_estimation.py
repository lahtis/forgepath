from __future__ import annotations

from functools import lru_cache
from typing import Any


def _heuristic_estimate(text: str, *, model: str = "", provider: str = "") -> int:
    s = text or ""
    if not s:
        return 0
    # Rough provider/model-family heuristics (chars per token).
    m = (model or "").lower()
    p = (provider or "").lower()
    cpt = 4.0
    if any(x in m for x in ("gpt", "o1", "o3", "o4")) or "openai" in p:
        cpt = 3.8
    elif "claude" in m or "anthropic" in p:
        cpt = 3.6
    elif "gemini" in m or "google" in p:
        cpt = 3.7
    elif any(x in m for x in ("qwen", "deepseek", "llama", "mistral")) or p in {"ollama", "ollama-local"}:
        cpt = 3.2
    # code tends to tokenize denser
    if "```" in s or "def " in s or "class " in s:
        cpt -= 0.2
    cpt = max(2.5, min(5.0, cpt))
    return max(1, int(len(s) / cpt))


@lru_cache(maxsize=8)
def _get_tiktoken_encoding(model: str):
    try:
        import tiktoken  # type: ignore
    except Exception:
        return None
    try:
        return tiktoken.encoding_for_model(model)
    except Exception:
        try:
            return tiktoken.get_encoding("cl100k_base")
        except Exception:
            return None


def estimate_text_tokens(text: str, *, model: str = "", provider: str = "") -> int:
    s = text or ""
    if not s:
        return 0
    enc = _get_tiktoken_encoding(model) if model else None
    if enc is not None:
        try:
            return max(1, len(enc.encode(s)))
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
