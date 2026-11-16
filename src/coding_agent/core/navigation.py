from __future__ import annotations

from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any


@dataclass
class LocationInfo:
    file: str | None
    line: int | None
    column: int | None
    name: str | None = None
    type: str | None = None
    description: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _load_jedi():
    try:
        import jedi  # type: ignore
    except Exception as e:  # pragma: no cover - depends on optional dependency
        raise RuntimeError(
            "jedi is not installed. Install optional dependency: pip install coding-agent[navigation]"
        ) from e
    return jedi


def _script_for_path(path: str | Path, source: str | None = None):
    jedi = _load_jedi()
    p = Path(path)
    code = source if source is not None else p.read_text(encoding="utf-8")
    # jedi.Script API varies slightly across versions; support common forms
    try:
        return jedi.Script(code=code, path=str(p))
    except TypeError:
        return jedi.Script(code, path=str(p))


def goto_definition(path: str | Path, line: int, column: int, source: str | None = None) -> list[dict[str, Any]]:
    """Find definitions for symbol at (1-based line, 0-based column). Requires jedi."""
    script = _script_for_path(path, source=source)
    defs = script.goto(line=line, column=column)
    out: list[LocationInfo] = []
    for d in defs or []:
        mod_path = getattr(d, "module_path", None)
        if mod_path is None:
            continue
        out.append(
            LocationInfo(
                file=str(mod_path),
                line=getattr(d, "line", None),
                column=getattr(d, "column", None),
                name=getattr(d, "name", None),
                type=getattr(d, "type", None),
                description=getattr(d, "description", None),
            )
        )
    # de-duplicate stable order
    seen = set()
    uniq = []
    for item in out:
        key = (item.file, item.line, item.column, item.name, item.type)
        if key in seen:
            continue
        seen.add(key)
        uniq.append(item.to_dict())
    return uniq


def find_references(
    path: str | Path,
    line: int,
    column: int,
    include_definitions: bool = True,
    source: str | None = None,
) -> list[dict[str, Any]]:
    """Find references for symbol at (1-based line, 0-based column). Requires jedi."""
    script = _script_for_path(path, source=source)
    try:
        refs = script.get_references(line=line, column=column, include_builtins=False)
    except TypeError:
        # older/newer signature differences
        refs = script.get_references(line=line, column=column)
    out: list[LocationInfo] = []
    for r in refs or []:
        mod_path = getattr(r, "module_path", None)
        if mod_path is None:
            continue
        is_def = bool(getattr(r, "is_definition", lambda: False)() if callable(getattr(r, "is_definition", None)) else getattr(r, "is_definition", False))
        if not include_definitions and is_def:
            continue
        out.append(
            LocationInfo(
                file=str(mod_path),
                line=getattr(r, "line", None),
                column=getattr(r, "column", None),
                name=getattr(r, "name", None),
                type=getattr(r, "type", None),
                description=getattr(r, "description", None),
            )
        )
    seen = set()
    uniq = []
    for item in out:
        key = (item.file, item.line, item.column, item.name, item.type)
        if key in seen:
            continue
        seen.add(key)
        uniq.append(item.to_dict())
    return uniq


def navigation_tool_specs() -> list[dict[str, Any]]:
    """Lightweight tool-interface descriptions (J2-compatible direction)."""
    return [
        {
            "name": "goto_definition",
            "description": "Find definition location for a Python symbol at file/line/column (1-based line, 0-based column). Requires optional 'jedi'.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "line": {"type": "integer", "minimum": 1},
                    "column": {"type": "integer", "minimum": 0},
                },
                "required": ["path", "line", "column"],
            },
        },
        {
            "name": "find_references",
            "description": "Find references/usages for a Python symbol at file/line/column (1-based line, 0-based column). Requires optional 'jedi'.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "line": {"type": "integer", "minimum": 1},
                    "column": {"type": "integer", "minimum": 0},
                    "include_definitions": {"type": "boolean", "default": True},
                },
                "required": ["path", "line", "column"],
            },
        },
    ]
