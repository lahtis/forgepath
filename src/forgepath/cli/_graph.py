"""Graph export commands."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from forgepath.core.context import build_repo_map
from forgepath.core.graph_export import export_graph

from ._helpers import EXIT_AGENT, EXIT_REPO


def add_graph_parser(subparsers: argparse._SubParsersAction) -> None:
    graph = subparsers.add_parser("graph", help="Python dependency graph utilities")
    commands = graph.add_subparsers(dest="graph_command", required=True)
    export = commands.add_parser("export", help="Export the Python dependency graph as JSON")
    export.add_argument("--repo", default=".", help="Directory to analyse (default: current directory)")
    export.add_argument("--output", "-o", default="graph-export.json", help="Output path (default: graph-export.json)")
    export.set_defaults(func=cmd_graph_export)


def cmd_graph_export(args: argparse.Namespace) -> int:
    try:
        repo = Path(args.repo).expanduser().resolve()
        if not repo.is_dir():
            print(f"error: repository directory not found: {repo}", file=sys.stderr)
            return EXIT_REPO
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"error: invalid repository directory: {exc}", file=sys.stderr)
        return EXIT_REPO

    try:
        graph = build_repo_map(repo).python_graph
        if graph is None:
            print("error: Python graph unavailable", file=sys.stderr)
            return EXIT_AGENT
        output = export_graph(graph, Path(args.output).expanduser())
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"error: graph export failed: {exc}", file=sys.stderr)
        return EXIT_AGENT
    print(f"wrote {output} ({len(graph.files)} files, {len(graph.edges)} edges)")
    return 0
