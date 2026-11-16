from __future__ import annotations

import ast
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass
class SymbolInfo:
    name: str
    kind: str
    lineno: int
    end_lineno: int | None = None
    docstring: str | None = None
    decorators: list[str] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "kind": self.kind,
            "lineno": self.lineno,
            "end_lineno": self.end_lineno,
            "docstring": self.docstring,
            "decorators": self.decorators or [],
        }


def _decorators(node: ast.AST) -> list[str]:
    decos = getattr(node, "decorator_list", None) or []
    out: list[str] = []
    for d in decos:
        try:
            out.append(ast.unparse(d))
        except Exception:
            out.append(type(d).__name__)
    return out


def list_symbols(source: str, path: str = "<string>") -> list[SymbolInfo]:
    """List top-level and nested functions/classes/methods from Python source (AST)."""
    tree = ast.parse(source, filename=path)
    out: list[SymbolInfo] = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            kind = type(node).__name__
            out.append(
                SymbolInfo(
                    name=node.name,
                    kind=kind,
                    lineno=getattr(node, "lineno", 0),
                    end_lineno=getattr(node, "end_lineno", None),
                    docstring=ast.get_docstring(node),
                    decorators=_decorators(node),
                )
            )
    return sorted(out, key=lambda s: (s.lineno, s.name))


def validate_python_syntax(source: str, path: str = "<string>") -> tuple[bool, str | None]:
    try:
        ast.parse(source, filename=path)
        return True, None
    except SyntaxError as e:
        loc = f" (line {e.lineno}, col {e.offset})" if e.lineno else ""
        return False, f"{e.msg}{loc}"


def chunk_by_ast(source: str, path: str) -> list[dict[str, Any]]:
    """Chunk Python source by function/class AST nodes for semantic/context use."""
    tree = ast.parse(source, filename=path)
    chunks: list[dict[str, Any]] = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            try:
                text = ast.get_source_segment(source, node) or ""
            except Exception:
                text = ""
            chunks.append(
                {
                    "text": text,
                    "metadata": {
                        "file": path,
                        "name": node.name,
                        "kind": type(node).__name__,
                        "lineno": getattr(node, "lineno", None),
                        "end_lineno": getattr(node, "end_lineno", None),
                        "docstring": ast.get_docstring(node),
                    },
                }
            )
    return sorted(chunks, key=lambda c: (c["metadata"].get("lineno") or 0, c["metadata"].get("name") or ""))


def analyze_file_symbols(path: Path) -> tuple[list[SymbolInfo], str | None]:
    """Return (symbols, error). Non-Python or parse errors reported as error string."""
    if path.suffix != ".py":
        return [], "not-python"
    try:
        source = path.read_text(encoding="utf-8")
    except Exception as e:
        return [], f"read-error: {e}"
    ok, err = validate_python_syntax(source, str(path))
    if not ok:
        return [], f"syntax-error: {err}"
    try:
        return list_symbols(source, str(path)), None
    except Exception as e:
        return [], f"parse-error: {e}"


def format_symbol_summary(symbols: list[SymbolInfo], max_items: int = 30) -> str:
    if not symbols:
        return "(no symbols)"
    lines = []
    for s in symbols[:max_items]:
        doc = (s.docstring or "").splitlines()[0].strip() if s.docstring else ""
        extra = f" - {doc[:80]}" if doc else ""
        lines.append(f"- {s.kind} {s.name} (line {s.lineno}){extra}")
    if len(symbols) > max_items:
        lines.append(f"- ... ({len(symbols) - max_items} more)")
    return "\n".join(lines)
