from __future__ import annotations

import ast
import symtable
from collections import OrderedDict
from collections.abc import Iterator
from dataclasses import dataclass
from hashlib import sha256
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
    qualname: str | None = None
    parent_qualname: str | None = None
    column_utf8: int | None = None
    end_column_utf8: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "kind": self.kind,
            "lineno": self.lineno,
            "end_lineno": self.end_lineno,
            "docstring": self.docstring,
            "decorators": self.decorators or [],
            "qualname": self.qualname,
            "parent_qualname": self.parent_qualname,
            "column_utf8": self.column_utf8,
            "end_column_utf8": self.end_column_utf8,
        }


PythonDeclaration = ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef
MAX_AST_CACHE_FILES = 64
MAX_AST_CACHE_SOURCE_BYTES = 512 * 1024


class PythonAstCache:
    """Reuse parsed trees during one run, bounded by file count and input size."""

    def __init__(self) -> None:
        self._trees: OrderedDict[tuple[str, bytes], tuple[ast.Module, int]] = OrderedDict()
        self._source_bytes = 0

    def parse(self, source: str, path: str) -> ast.Module:
        data = source.encode("utf-8")
        size = len(data)
        if size > MAX_AST_CACHE_SOURCE_BYTES:
            return parse_python(source, path)
        key = (path, sha256(data).digest())
        cached = self._trees.get(key)
        if cached is not None:
            self._trees.move_to_end(key)
            return cached[0]

        tree = parse_python(source, path)
        while (
            len(self._trees) >= MAX_AST_CACHE_FILES
            or self._source_bytes + size > MAX_AST_CACHE_SOURCE_BYTES
        ):
            _, (_, evicted_size) = self._trees.popitem(last=False)
            self._source_bytes -= evicted_size
        self._trees[key] = (tree, size)
        self._source_bytes += size
        return tree


def parse_python(
    source: str, path: str = "<unknown>", *, ast_cache: PythonAstCache | None = None,
) -> ast.Module:
    if ast_cache is not None:
        return ast_cache.parse(source, path)
    # A UTF-8 BOM is a file marker and is outside the AST's source coordinates.
    return ast.parse(source.removeprefix("\ufeff"), filename=path)


def _declarations(tree: ast.Module) -> Iterator[tuple[PythonDeclaration, str, str | None]]:
    pending: list[tuple[ast.AST, str | None]] = [(tree, None)]
    while pending:
        node, parent = pending.pop()
        if isinstance(node, PythonDeclaration):
            qualname = f"{parent}.{node.name}" if parent else node.name
            yield node, qualname, parent
            parent = qualname
        pending.extend((child, parent) for child in reversed(list(ast.iter_child_nodes(node))))


def _decorators(node: ast.AST) -> list[str]:
    decos = getattr(node, "decorator_list", None) or []
    out: list[str] = []
    for d in decos:
        try:
            out.append(ast.unparse(d))
        except Exception:
            out.append(type(d).__name__)
    return out


def _symbols_from_tree(tree: ast.Module) -> list[SymbolInfo]:
    symbols = [
        SymbolInfo(
            name=node.name,
            kind=type(node).__name__,
            lineno=node.lineno,
            end_lineno=node.end_lineno,
            docstring=ast.get_docstring(node),
            decorators=_decorators(node),
            qualname=qualname,
            parent_qualname=parent,
            column_utf8=node.col_offset,
            end_column_utf8=node.end_col_offset,
        )
        for node, qualname, parent in _declarations(tree)
    ]
    return sorted(symbols, key=lambda symbol: (symbol.lineno, symbol.name))


def list_symbols(source: str, path: str = "<string>") -> list[SymbolInfo]:
    """List top-level and nested functions, classes and methods from Python source."""
    return _symbols_from_tree(parse_python(source, path))


def _format_syntax_error(error: SyntaxError | ValueError) -> str:
    if isinstance(error, ValueError):
        return str(error)
    if not error.lineno:
        return error.msg
    column = f", col {error.offset}" if error.offset and error.offset > 0 else ""
    return f"{error.msg} (line {error.lineno}{column})"


def _format_parse_error(error: RecursionError | MemoryError) -> str:
    detail = f": {error}" if str(error) else ""
    return f"parse-error: {type(error).__name__}{detail}"


def validate_python_syntax(source: str, path: str = "<string>") -> tuple[bool, str | None]:
    try:
        parse_python(source, path)
        return True, None
    except (SyntaxError, ValueError) as e:
        return False, _format_syntax_error(e)
    except (RecursionError, MemoryError) as e:
        return False, _format_parse_error(e)


def _node_signature(source: str, node: ast.AST) -> str | None:
    seg = ast.get_source_segment(source, node) or ""
    for line in seg.splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        return s[:200]
    return None


def chunk_by_ast(source: str, path: str) -> list[dict[str, Any]]:
    """Chunk Python source by function/class AST nodes for semantic/context use."""
    tree = parse_python(source, path)
    source = source.removeprefix("\ufeff")
    chunks: list[dict[str, Any]] = []

    # Module-level context chunk (imports + module docstring) helps semantic search/navigation.
    module_lines: list[str] = []
    mod_doc = ast.get_docstring(tree)
    if mod_doc:
        module_lines.append(f'"""module doc: {mod_doc.splitlines()[0].strip()[:120]}"""')
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            seg = ast.get_source_segment(source, node)
            if seg:
                module_lines.append(seg.strip())
    if module_lines:
        chunks.append(
            {
                "text": "\n".join(module_lines)[:4000],
                "metadata": {
                    "file": path,
                    "name": "<module>",
                    "kind": "Module",
                    "lineno": 1,
                    "end_lineno": min(len(source.splitlines()), 1 + len(module_lines)),
                    "docstring": mod_doc,
                    "qualname": "<module>",
                    "parent_qualname": None,
                    "decorators": [],
                    "signature": module_lines[0][:200],
                },
            }
        )

    for node, qualname, parent in _declarations(tree):
        chunks.append(
            {
                "text": ast.get_source_segment(source, node) or "",
                "metadata": {
                    "file": path,
                    "name": node.name,
                    "kind": type(node).__name__,
                    "lineno": node.lineno,
                    "end_lineno": node.end_lineno,
                    "docstring": ast.get_docstring(node),
                    "decorators": _decorators(node),
                    "signature": _node_signature(source, node),
                    "qualname": qualname,
                    "parent_qualname": parent,
                    "column_utf8": node.col_offset,
                    "end_column_utf8": node.end_col_offset,
                },
            }
        )
    # Refine oversized chunks for token/embedding budgets.
    max_chars = 4000
    overlap = 200
    refined: list[dict[str, Any]] = []
    for ch in chunks:
        text = ch.get("text") or ""
        if len(text) <= max_chars:
            refined.append(ch)
            continue
        meta = dict(ch.get("metadata") or {})
        start = 0
        part = 1
        while start < len(text) and len(refined) < 500:
            end = min(len(text), start + max_chars)
            sub = text[start:end]
            sub_meta = dict(meta)
            sub_meta["part"] = part
            sub_meta["truncated"] = end < len(text)
            refined.append({"text": sub, "metadata": sub_meta})
            if end >= len(text):
                break
            start = max(0, end - overlap)
            part += 1
    return sorted(refined, key=lambda c: (c["metadata"].get("lineno") or 0, c["metadata"].get("part") or 0, c["metadata"].get("name") or ""))


def analyze_file_symbols(
    path: Path, *, ast_cache: PythonAstCache | None = None,
) -> tuple[list[SymbolInfo], str | None]:
    """Return (symbols, error). Non-Python or parse errors reported as error string."""
    if path.suffix.lower() != ".py":
        return [], "not-python"
    try:
        source = path.read_text(encoding="utf-8")
    except Exception as e:
        return [], f"read-error: {e}"
    try:
        tree = parse_python(source, str(path), ast_cache=ast_cache)
    except (SyntaxError, ValueError) as exc:
        return [], f"syntax-error: {_format_syntax_error(exc)}"
    except (RecursionError, MemoryError) as exc:
        return [], _format_parse_error(exc)
    try:
        return _symbols_from_tree(tree), None
    except Exception as e:
        return [], f"parse-error: {e}"


def format_symbol_summary(symbols: list[SymbolInfo], max_items: int = 30) -> str:
    if not symbols:
        return "(no symbols)"
    lines = []
    for s in symbols[:max_items]:
        doc = (s.docstring or "").splitlines()[0].strip() if s.docstring else ""
        decos = [d for d in (s.decorators or []) if d]
        deco_txt = f" [{', '.join(decos[:2])}{'...' if len(decos) > 2 else ''}]" if decos else ""
        extra = f" - {doc[:80]}" if doc else ""
        end = f"-{s.end_lineno}" if s.end_lineno and s.end_lineno != s.lineno else ""
        lines.append(f"- {s.kind} {s.qualname or s.name} (line {s.lineno}{end}){deco_txt}{extra}")
    if len(symbols) > max_items:
        lines.append(f"- ... ({len(symbols) - max_items} more)")
    return "\n".join(lines)


def _call_name(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        parts: list[str] = []
        cur: ast.AST | None = node
        while isinstance(cur, ast.Attribute):
            parts.append(cur.attr)
            cur = cur.value
        if isinstance(cur, ast.Name):
            parts.append(cur.id)
        elif isinstance(cur, ast.Call):
            inner = _call_name(cur.func)
            parts.append(f"{inner}()" if inner else "<call>")
        else:
            return None
        return ".".join(reversed(parts))
    if isinstance(node, ast.Call):
        return _call_name(node.func)
    return None


def _symtable_scopes(source: str, path: str) -> list[dict[str, Any]]:
    try:
        st = symtable.symtable(source, path, "exec")
    except Exception:
        return []
    out: list[dict[str, Any]] = []

    def walk(table: symtable.SymbolTable, depth: int = 0) -> None:
        if depth > 4 or len(out) >= 200:
            return
        syms = []
        for s in table.get_symbols():
            if len(syms) >= 50:
                break
            syms.append(
                {
                    "name": s.get_name(),
                    "is_global": s.is_global(),
                    "is_local": s.is_local(),
                    "is_imported": s.is_imported(),
                    "is_parameter": s.is_parameter(),
                }
            )
        out.append(
            {
                "name": table.get_name(),
                "type": table.get_type(),
                "lineno": table.get_lineno(),
                "symbols": syms,
            }
        )
        for child in table.get_children():
            walk(child, depth + 1)

    walk(st)
    return out


def analyze_python_outline(
    source: str, path: str = "<string>", *, max_calls: int = 400
) -> dict[str, Any]:
    """Collect imports, declarations, and in-file call edges (stdlib AST + symtable)."""
    tree = parse_python(source, path)
    source = source.removeprefix("\ufeff")
    imports: list[dict[str, Any]] = []
    for node in tree.body:
        if isinstance(node, ast.Import):
            for alias in node.names:
                imports.append(
                    {
                        "kind": "import",
                        "module": alias.name,
                        "name": alias.asname or alias.name.split(".")[-1],
                        "lineno": node.lineno,
                    }
                )
        elif isinstance(node, ast.ImportFrom):
            mod = "." * int(getattr(node, "level", 0) or 0) + (node.module or "")
            for alias in node.names:
                imports.append(
                    {
                        "kind": "from",
                        "module": mod,
                        "name": alias.asname or alias.name,
                        "imported": alias.name,
                        "lineno": node.lineno,
                    }
                )

    symbols = [s.to_dict() for s in _symbols_from_tree(tree)]
    calls: list[dict[str, Any]] = []
    scope_stack: list[str] = []

    class _Visitor(ast.NodeVisitor):
        def _enter(self, node: PythonDeclaration) -> None:
            scope_stack.append(node.name)
            self.generic_visit(node)
            scope_stack.pop()

        def visit_FunctionDef(self, node: ast.FunctionDef) -> None:  # noqa: N802
            self._enter(node)

        def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:  # noqa: N802
            self._enter(node)

        def visit_ClassDef(self, node: ast.ClassDef) -> None:  # noqa: N802
            self._enter(node)

        def visit_Call(self, node: ast.Call) -> None:  # noqa: N802
            if len(calls) < max_calls:
                callee = _call_name(node.func)
                if callee:
                    calls.append(
                        {
                            "caller": ".".join(scope_stack) if scope_stack else "<module>",
                            "callee": callee,
                            "lineno": getattr(node, "lineno", None),
                        }
                    )
            self.generic_visit(node)

    _Visitor().visit(tree)

    by_caller: dict[str, list[str]] = {}
    for edge in calls:
        caller = str(edge.get("caller") or "<module>")
        callee = str(edge.get("callee") or "")
        if not callee:
            continue
        bucket = by_caller.setdefault(caller, [])
        if callee not in bucket:
            bucket.append(callee)

    scopes = _symtable_scopes(source, path)
    return {
        "path": path,
        "imports": imports,
        "symbols": symbols,
        "calls": calls,
        "calls_by_caller": by_caller,
        "scopes": scopes,
        "summary": {
            "imports": len(imports),
            "symbols": len(symbols),
            "calls": len(calls),
            "callers": len(by_caller),
            "scopes": len(scopes),
        },
    }


# --- Call-site scanning (F1) ---

def scan_python_call_sites(
    paths: list[str] | tuple[str, ...],
    specs: list[dict[str, Any]] | tuple[dict[str, Any], ...],
    *,
    ignore_dirs: list[str] | tuple[str, ...] | None = None,
    include_globs: list[str] | tuple[str, ...] | None = None,
) -> dict[str, Any]:
    """Scan Python files for configured call sites (AST, no execution/import)."""
    from .call_site_scanner import scan_paths

    result = scan_paths(
        paths,
        specs,
        ignore_dirs=ignore_dirs,
        include_globs=include_globs,
    )
    return result.to_dict()
