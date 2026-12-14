"""Fit generated Planner and Coder prompt sections to a model context window."""

import re
from typing import Any

from .token_estimation import estimate_messages_tokens

# These delimiters match the generated Planner, Coder and edit templates.
_MAP = re.compile(r"\ARepository map:\n(.*?)(?=\n\n(?:Task:|Repository evidence))", re.S)
_EVIDENCE = re.compile(r'<retrieved_data source="repo_evidence">\n(.*?)\n</retrieved_data>', re.S)
_FILES = re.compile(r'<retrieved_data source="file_context">\n(.*?)\n</retrieved_data>', re.S)


def fit_context(
    messages: list[dict[str, Any]], *, input_limit: int, model: str, provider: str,
) -> tuple[list[dict[str, Any]], int, dict[str, int]] | None:
    """Shrink optional sections, preserving instructions, task, and plan."""
    def estimate(items: list[dict[str, Any]]) -> int:
        return estimate_messages_tokens(items, model=model, provider=provider)

    original_tokens = estimate(messages)
    if original_tokens <= input_limit:
        return messages, original_tokens, {}

    fitted = [dict(message) for message in messages]
    sections = []
    user = next((message for message in fitted if message.get("role") == "user"), None)
    if user is not None and isinstance(user.get("content"), str):
        initial_map = _MAP.search(user["content"])
        if initial_map:
            has_evidence = user["content"][initial_map.end():].startswith("\n\nRepository evidence")
            patterns = [("repo_map", _MAP)]
            if has_evidence:
                patterns.extend([("repo_evidence", _EVIDENCE), ("file_context", _FILES)])
            for name, pattern in patterns:
                content = user["content"]
                match = pattern.search(content)
                if match:
                    sections.append((name, pattern, match[1]))
                    start, end = match.span(1)
                    user["content"] = content[:start] + content[end:]
    if estimate(fitted) > input_limit:
        return None

    # Fill in reverse order so selected source takes priority over evidence and the map.
    trimmed = {}
    for name, pattern, text in reversed(sections):
        current = user["content"]
        start, end = pattern.search(current).span(1)
        lines = text.splitlines(keepends=True)
        low, high = 0, len(lines)
        while low < high:
            middle = (low + high + 1) // 2
            user["content"] = current[:start] + "".join(lines[:middle]).rstrip() + current[end:]
            if estimate(fitted) <= input_limit:
                low = middle
            else:
                high = middle - 1
        user["content"] = current[:start] + "".join(lines[:low]).rstrip() + current[end:]
        if low < len(lines):
            trimmed[name] = len(lines) - low
    return fitted, estimate(fitted), trimmed
