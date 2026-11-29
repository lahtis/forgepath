from __future__ import annotations

from pathlib import Path
from typing import Any


class ToolValidationError(ValueError):
    """Raised when tool arguments fail centralized validation."""


def validate_tool_args(tool_name: str, args: dict[str, Any], *, repo_path: Path | None = None) -> None:
    if not isinstance(args, dict):
        raise ToolValidationError(f"{tool_name}: args must be an object/dict")

    # Basic size/type guards to prevent accidental huge payloads
    for k, v in args.items():
        if isinstance(v, str) and len(v) > 2_000_000:
            raise ToolValidationError(f"{tool_name}: argument '{k}' is too large")

    # Path safety for common path-bearing arguments when repo_path is provided
    if repo_path is None:
        return
    root = repo_path.resolve()
    path_keys = ("path", "cwd")
    for key in path_keys:
        val = args.get(key)
        if val is None or not isinstance(val, str) or val == "":
            continue
        # cwd may be '.' etc; path may be relative
        target = (root / val).resolve()
        if target != root and root not in target.parents:
            raise ToolValidationError(f"{tool_name}: {key} escapes repository root")

    # list of paths (if any tool adds later)
    paths_val = args.get("paths")
    if isinstance(paths_val, list):
        for i, p in enumerate(paths_val):
            if not isinstance(p, str):
                continue
            target = (root / p).resolve()
            if target != root and root not in target.parents:
                raise ToolValidationError(f"{tool_name}: paths[{i}] escapes repository root")
