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
) -> list[dict[str, Any]] | None:
    """Shrink optional sections, preserving instructions, task, and plan."""
    def fits(items: list[dict[str, Any]]) -> bool:
        return estimate_messages_tokens(items, model=model, provider=provider) <= input_limit

    if fits(messages):
        return messages

    fitted = [dict(message) for message in messages]
    sections = []
    user = next((message for message in fitted if message.get("role") == "user"), None)
    if user is not None and isinstance(user.get("content"), str):
        initial_map = _MAP.search(user["content"])
        if initial_map:
            has_evidence = user["content"][initial_map.end():].startswith("\n\nRepository evidence")
            patterns = (_MAP, _EVIDENCE, _FILES) if has_evidence else (_MAP,)
            for pattern in patterns:
                content = user["content"]
                match = pattern.search(content)
                if match:
                    sections.append((pattern, match[1]))
                    start, end = match.span(1)
                    user["content"] = content[:start] + content[end:]
    if not fits(fitted):
        return None

    # Fill in reverse order so selected source takes priority over evidence and the map.
    for pattern, text in reversed(sections):
        current = user["content"]
        start, end = pattern.search(current).span(1)
        lines = text.splitlines(keepends=True)
        low, high = 0, len(lines)
        while low < high:
            middle = (low + high + 1) // 2
            user["content"] = current[:start] + "".join(lines[:middle]).rstrip() + current[end:]
            if fits(fitted):
                low = middle
            else:
                high = middle - 1
        user["content"] = current[:start] + "".join(lines[:low]).rstrip() + current[end:]
    return fitted
