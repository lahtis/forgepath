from __future__ import annotations

import argparse
import json
from pathlib import Path

from forgepath.core import analysis_core


def add_analyze_parser(subparsers: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    p = subparsers.add_parser("analyze", help="Run shared analysis-core queries (JSON)")
    sub = p.add_subparsers(dest="analyze_command", required=True)

    sym = sub.add_parser("symbols", help="List Python symbols in a file")
    sym.add_argument("path")
    sym.add_argument("--json", action="store_true")
    sym.set_defaults(func=_cmd_symbols)

    outl = sub.add_parser("outline", help="Analyze Python file outline")
    outl.add_argument("path")
    outl.add_argument("--max-calls", type=int, default=400)
    outl.add_argument("--json", action="store_true")
    outl.set_defaults(func=_cmd_outline)

    gr = sub.add_parser("graph", help="Build Python dependency graph summary for a repo")
    gr.add_argument("repo", nargs="?", default=".")
    gr.add_argument("--max-file-bytes", type=int, default=200_000)
    gr.add_argument("--json", action="store_true")
    gr.set_defaults(func=_cmd_graph)

    q = sub.add_parser("quality", help="Run lightweight quality/syntax check for a Python file")
    q.add_argument("path")
    q.add_argument("--json", action="store_true")
    q.set_defaults(func=_cmd_quality)


def _emit(payload: dict, as_json: bool) -> int:
    if as_json:
        print(json.dumps(payload, ensure_ascii=False))
    else:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload.get("status") in {"ok", None} else 1


def _cmd_symbols(args: argparse.Namespace) -> int:
    return _emit(analysis_core.symbols(args.path), bool(args.json))


def _cmd_outline(args: argparse.Namespace) -> int:
    return _emit(analysis_core.outline(args.path, max_calls=args.max_calls), bool(args.json))


def _cmd_graph(args: argparse.Namespace) -> int:
    return _emit(analysis_core.graph(args.repo, max_file_bytes=args.max_file_bytes), bool(args.json))


def _cmd_quality(args: argparse.Namespace) -> int:
    return _emit(analysis_core.quality(args.path), bool(args.json))
