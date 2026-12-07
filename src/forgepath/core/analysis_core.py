"""Shared analysis core for agent tools and analyzer CLI.

Provides stable, JSON-serializable analysis functions with lightweight defaults.
Heavy checks are optional and should be invoked explicitly.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from .code_intel import analyze_file_symbols, analyze_python_outline, format_symbol_summary, resolve_python_name_in_file, validate_python_syntax
from .python_graph import build_python_graph, collect_facts
from .context import build_repo_map


def symbols(path: str | Path) -> dict[str, Any]:
    p = Path(path)
    syms, err = analyze_file_symbols(p)
    return {
        "status": "ok" if err is None else "error",
        "path": str(p),
        "symbols": [s.to_dict() for s in syms],
        "summary": format_symbol_summary(syms),
        "error": err,
    }


def outline(path: str | Path, *, max_calls: int = 400) -> dict[str, Any]:
    p = Path(path)
    source = p.read_text(encoding="utf-8")
    return {"status": "ok", **analyze_python_outline(source, str(p), max_calls=max_calls)}


def resolve_name(path: str | Path, line: int, column: int = 0, *, name: str | None = None, repo_root: str | Path | None = None) -> dict[str, Any]:
    p = Path(path)
    source = p.read_text(encoding="utf-8")
    root = Path(repo_root).resolve() if repo_root else None
    return resolve_python_name_in_file(source, str(p), line=line, column=column, name=name, repo_root=root)


def graph(repo_root: str | Path, *, max_file_bytes: int = 200_000) -> dict[str, Any]:
    root = Path(repo_root).resolve()
    repo_map = build_repo_map(root, max_file_bytes=max_file_bytes)
    g = repo_map.python_graph
    nodes = sorted(g.files) if g else []
    edges = []
    if g:
        for dep in g.edges[:5000]:
            edges.append({
                "source": dep.source,
                "target": dep.target,
                "kind": dep.kind,
                "line": dep.line,
                "symbol": dep.symbol,
                "confidence": dep.confidence,
            })
    return {
        "status": "ok",
        "root": str(root),
        "file_count": repo_map.file_count,
        "python_file_count": repo_map.python_file_count,
        "nodes": nodes,
        "edges": edges,
        "edge_count": len(g.edges) if g else 0,
    }


def quality(path: str | Path) -> dict[str, Any]:
    p = Path(path)
    source = p.read_text(encoding="utf-8")
    ok, err = validate_python_syntax(source, str(p))
    return {"status": "ok" if ok else "error", "path": str(p), "syntax_ok": ok, "error": err}
