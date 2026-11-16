from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass
class TreeSitterSymbol:
    name: str
    kind: str
    lineno: int
    end_lineno: int | None
    text: str = ""

    def to_chunk(self, path: str) -> dict[str, Any]:
        return {
            "text": self.text,
            "metadata": {
                "file": path,
                "name": self.name,
                "kind": self.kind,
                "lineno": self.lineno,
                "end_lineno": self.end_lineno,
                "docstring": None,
            },
        }


def _get_language_and_parser(suffix: str):
    """Best-effort language/parser resolution across common tree-sitter packaging layouts."""
    try:
        import tree_sitter  # type: ignore
    except Exception as e:
        raise RuntimeError("tree_sitter not installed") from e

    suffix = suffix.lower()
    lang = None
    # Newer bindings sometimes have Language/Parser differently; try common language packages
    candidates = []
    if suffix == ".py":
        candidates = [("tree_sitter_python", "language"), ("tree_sitter_languages", "get_language:python")]
    elif suffix in {".js", ".jsx"}:
        candidates = [("tree_sitter_javascript", "language"), ("tree_sitter_languages", "get_language:javascript")]
    elif suffix in {".ts"}:
        candidates = [("tree_sitter_typescript", "language_typescript"), ("tree_sitter_languages", "get_language:typescript")]
    elif suffix in {".tsx"}:
        candidates = [("tree_sitter_typescript", "language_tsx"), ("tree_sitter_languages", "get_language:tsx")]
    elif suffix == ".go":
        candidates = [("tree_sitter_go", "language"), ("tree_sitter_languages", "get_language:go")]
    elif suffix == ".rs":
        candidates = [("tree_sitter_rust", "language"), ("tree_sitter_languages", "get_language:rust")]
    elif suffix in {".c", ".h"}:
        candidates = [("tree_sitter_c", "language"), ("tree_sitter_languages", "get_language:c")]
    elif suffix in {".cpp", ".cc", ".cxx", ".hpp"}:
        candidates = [("tree_sitter_cpp", "language"), ("tree_sitter_languages", "get_language:cpp")]

    for mod_name, attr in candidates:
        try:
            mod = __import__(mod_name, fromlist=[attr.split(":")[0]])
            if attr.startswith("get_language:"):
                lang_name = attr.split(":", 1)[1]
                get_language = getattr(mod, "get_language")
                lang_obj = get_language(lang_name)
            else:
                lang_obj = getattr(mod, attr)()
            # language() may return capsule or Language object depending on versions
            if hasattr(tree_sitter, "Language") and not isinstance(lang_obj, tree_sitter.Language):
                try:
                    lang_obj = tree_sitter.Language(lang_obj)
                except Exception:
                    pass
            lang = lang_obj
            break
        except Exception:
            continue
    if lang is None:
        raise RuntimeError(f"No tree-sitter language available for {suffix}")

    # Parser init differs between versions
    parser = None
    if hasattr(tree_sitter, "Parser"):
        try:
            parser = tree_sitter.Parser(lang)  # newer API
        except Exception:
            parser = tree_sitter.Parser()
            if hasattr(parser, "set_language"):
                parser.set_language(lang)
            elif hasattr(parser, "language"):
                parser.language = lang
    if parser is None:
        raise RuntimeError("Unable to initialize tree-sitter parser")
    return lang, parser


def chunk_with_tree_sitter(path: Path, source: str) -> list[dict[str, Any]]:
    """Extract coarse symbol/chunk spans using tree-sitter when available."""
    try:
        _, parser = _get_language_and_parser(path.suffix)
    except Exception:
        return []
    try:
        tree = parser.parse(bytes(source, "utf-8"))
    except Exception:
        return []
    root = tree.root_node
    # Node types that commonly represent top-level/named symbols across languages
    wanted = {
        "function_definition",
        "function_declaration",
        "method_definition",
        "class_definition",
        "class_declaration",
        "struct_item",
        "enum_item",
        "impl_item",
        "interface_declaration",
        "type_alias_declaration",
        "lexical_declaration",
        "export_statement",
        "module",
    }
    chunks: list[dict[str, Any]] = []

    def name_for(node):
        for child in getattr(node, "children", []) or []:
            if child.type in {"identifier", "name", "type_identifier", "field_identifier", "property_identifier"}:
                try:
                    return source[child.start_byte:child.end_byte]
                except Exception:
                    pass
        # fallback: first named child text fragment
        return None

    def walk(node):
        if node.type in wanted:
            start = node.start_point[0] + 1
            end = node.end_point[0] + 1
            text = source[node.start_byte:node.end_byte]
            if text.strip():
                chunks.append(
                    {
                        "text": text[:4000],
                        "metadata": {
                            "file": str(path),
                            "name": name_for(node),
                            "kind": node.type,
                            "lineno": start,
                            "end_lineno": end,
                            "docstring": None,
                            "backend": "tree-sitter",
                        },
                    }
                )
        for child in getattr(node, "children", []) or []:
            walk(child)

    walk(root)
    if chunks:
        # prefer larger/top-level-ish unique spans by start
        chunks.sort(key=lambda c: (c["metadata"].get("lineno") or 0, -(c["metadata"].get("end_lineno") or 0)))
        uniq = []
        seen = set()
        for c in chunks:
            k = (c["metadata"].get("lineno"), c["metadata"].get("end_lineno"), c["metadata"].get("name"), c["metadata"].get("kind"))
            if k in seen:
                continue
            seen.add(k)
            uniq.append(c)
        return uniq[:300]
    return []
