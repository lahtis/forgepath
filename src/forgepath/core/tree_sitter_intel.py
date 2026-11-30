from __future__ import annotations

import logging
from importlib import import_module
from pathlib import Path
from threading import local
from typing import Any

logger = logging.getLogger(__name__)

_LANGUAGES = {
    ".py": "python",
    ".js": "javascript",
    ".jsx": "javascript",
    ".ts": "typescript",
    ".tsx": "tsx",
    ".go": "go",
    ".rs": "rust",
    ".c": "c",
    ".h": "c",
    ".cpp": "cpp",
    ".cc": "cpp",
    ".cxx": "cpp",
    ".hpp": "cpp",
}
_PARSERS = local()
_MAX_CHARS = 4000
_MAX_CHUNKS = 300
_CONTAINERS = {"class_definition", "class_declaration", "impl_item", "interface_declaration"}
_DECLARATIONS = _CONTAINERS | {
    "function_definition",
    "function_declaration",
    "method_definition",
    "struct_item",
    "enum_item",
    "type_alias_declaration",
    "lexical_declaration",
}
_NAME_TYPES = {"identifier", "name", "type_identifier", "field_identifier", "property_identifier"}


def _get_language_and_parser(suffix: str):
    """Resolve an optional grammar and reuse its parser within the current thread."""
    grammar = _LANGUAGES[suffix.lower()]
    cache = getattr(_PARSERS, "by_grammar", None)
    if cache is None:
        cache = _PARSERS.by_grammar = {}
    if grammar in cache:
        return cache[grammar]

    tree_sitter = import_module("tree_sitter")
    package = "typescript" if grammar == "tsx" else grammar
    method = {"typescript": "language_typescript", "tsx": "language_tsx"}.get(grammar, "language")
    candidates = [
        (f"tree_sitter_{package}", method, ()),
        ("tree_sitter_languages", "get_language", (grammar,)),
    ]
    failures = []
    for module_name, method, args in candidates:
        try:
            loader = getattr(import_module(module_name), method)
            language = loader(*args)
            language_type = getattr(tree_sitter, "Language", None)
            if language_type is not None and not isinstance(language, language_type):
                language = language_type(language)

            try:
                parser = tree_sitter.Parser(language)
            except TypeError:
                parser = tree_sitter.Parser()
                if hasattr(parser, "set_language"):
                    parser.set_language(language)
                else:
                    parser.language = language
        except Exception as exc:
            failures.append(f"{module_name}: {type(exc).__name__}: {exc}")
            continue

        cache[grammar] = (language, parser)
        return cache[grammar]

    raise RuntimeError(f"No usable Tree-sitter grammar for {grammar} ({'; '.join(failures)})")


def chunk_with_tree_sitter(path: Path, source: str) -> list[dict[str, Any]]:
    """Extract non-overlapping declaration chunks when Tree-sitter is available."""
    if path.suffix.lower() not in _LANGUAGES:
        return []
    try:
        _, parser = _get_language_and_parser(path.suffix)
    except Exception as exc:
        logger.debug("Tree-sitter initialization failed for %s: %s", path, exc)
        return []
    try:
        source_bytes = source.encode("utf-8")
        tree = parser.parse(source_bytes)
        if tree is None:
            logger.debug("Tree-sitter returned no tree for %s", path)
            return []
    except Exception as exc:
        logger.debug("Tree-sitter parsing failed for %s: %s", path, exc)
        return []

    chunks: list[dict[str, Any]] = []
    seen: set[tuple[int, int]] = set()

    def source_span(node):
        return source_bytes[node.start_byte:node.end_byte].decode("utf-8", errors="replace")

    def name_for(node):
        name_field = getattr(node, "child_by_field_name", None)
        name = name_field("name") if name_field else None
        if name is None:
            name = next((child for child in node.children if child.type in _NAME_TYPES), None)
        return source_span(name) if name is not None else None

    def walk_children(node):
        for child in node.children:
            if len(chunks) >= _MAX_CHUNKS:
                break
            walk(child)

    def walk(node):
        if node.type not in _DECLARATIONS:
            walk_children(node)
            return

        span = (node.start_byte, node.end_byte)
        if span in seen:
            return
        seen.add(span)
        source_text = source_span(node)
        text = source_text[:_MAX_CHARS]
        truncated = len(source_text) > _MAX_CHARS
        if truncated and node.type in _CONTAINERS:
            # Prefer members of a large container to an overlapping prefix.
            before = len(chunks)
            walk_children(node)
            if len(chunks) > before:
                return
        if not text.strip():
            return

        start = node.start_point[0] + 1
        end_point = getattr(node, "end_point", None)
        try:
            actual_end = int(end_point[0]) + 1 if end_point is not None else start + text[:-1].count("\n")
        except Exception:
            actual_end = start + text[:-1].count("\n")
        sig = next((ln.strip()[:200] for ln in source_text.splitlines() if ln.strip()), None)
        chunks.append(
            {
                "text": text,
                "metadata": {
                    "file": str(path),
                    "name": name_for(node),
                    "qualname": name_for(node),
                    "parent_qualname": None,
                    "kind": node.type,
                    "lineno": start,
                    "end_lineno": actual_end,
                    "docstring": None,
                    "decorators": [],
                    "signature": sig,
                    "backend": "tree-sitter",
                    "truncated": truncated,
                },
            }
        )

    walk(tree.root_node)
    return chunks
