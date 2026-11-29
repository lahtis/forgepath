"""Forgepath's version 1 JSON export for its Python dependency graph.

The exporter uses Forgepath's PythonGraph and the standard library.
It runs without a Code Atlas installation.

Files and edge endpoints use the paths in the graph. Definitions index
casefold-normalized symbol names by file path. Original symbol spelling and
definition line numbers require separate data.

Edges are ordered by source, target, kind, line, symbol (empty for null), and
confidence. Null sorts before the empty string when those keys are equal.
"""

from __future__ import annotations

import json
from pathlib import Path

from .python_graph import Dependency, PythonGraph


def _edge_payload(edge: Dependency) -> dict[str, str | int | None]:
    return {
        "source": edge.source,
        "target": edge.target,
        "kind": edge.kind,
        "line": edge.line,
        "symbol": edge.symbol,
        "confidence": edge.confidence,
    }


def export_graph(graph: PythonGraph, output_path: Path) -> Path:
    """Write the graph as deterministic UTF-8 JSON and return its path."""
    edges = sorted(
        graph.edges,
        key=lambda edge: (
            edge.source,
            edge.target,
            edge.kind,
            edge.line,
            edge.symbol or "",
            edge.confidence,
            edge.symbol is not None,
        ),
    )
    payload = {
        "version": 1,
        "files": sorted(graph.files),
        "definitions": {name: sorted(paths) for name, paths in sorted(graph.definitions.items())},
        "edges": [_edge_payload(edge) for edge in edges],
    }
    output_path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return output_path
