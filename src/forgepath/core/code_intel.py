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


def _split_chunk_text(text: str, max_chars: int) -> list[str]:
    if max_chars <= 0 or len(text) <= max_chars:
        return [text]
    lines = text.splitlines()
    parts: list[str] = []
    cur: list[str] = []
    cur_len = 0
    for line in lines:
        add = len(line) + 1
        if cur and (cur_len + add) > max_chars:
            parts.append("\n".join(cur))
            cur = [line]
            cur_len = len(line)
        else:
            cur.append(line)
            cur_len += add
    if cur:
        parts.append("\n".join(cur))
    # Hard fallback for single very long lines.
    out: list[str] = []
    for p in parts:
        if len(p) <= max_chars:
            out.append(p)
        else:
            for i in range(0, len(p), max_chars):
                out.append(p[i:i + max_chars])
    return out or [text[:max_chars]]


def calibrate_chunk_budget(sample_sizes: list[int], *, default: int = 1800, min_chars: int = 600, max_chars: int = 4000) -> int:
    """Pick a chunk char budget from observed chunk sizes (simple data-driven heuristic)."""
    vals = sorted(int(v) for v in sample_sizes if isinstance(v, (int, float)) and v > 0)
    if not vals:
        return default
    # Use p75 capped to bounds; keeps most chunks intact while limiting outliers.
    idx = max(0, min(len(vals) - 1, int(0.75 * (len(vals) - 1))))
    p75 = vals[idx]
    budget = max(min_chars, min(max_chars, p75))
    return int(budget)


def chunk_by_ast(source: str, path: str, *, max_chunk_chars: int = 1800) -> list[dict[str, Any]]:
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
        module_text = "\n".join(module_lines)[:4000]
        for part_i, part in enumerate(_split_chunk_text(module_text, max_chunk_chars)):
            chunks.append(
                {
                    "text": part,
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
                        "chunk_part": part_i,
                    },
                }
            )

    for node, qualname, parent in _declarations(tree):
        text = ast.get_source_segment(source, node) or ""
        parts = _split_chunk_text(text, max_chunk_chars)
        for part_i, part in enumerate(parts):
            chunks.append(
                {
                    "text": part,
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
                        "chunk_part": part_i,
                    },
                }
            )
    # Safety cap: keep chunk sizes bounded even if caller passes large budget.
    hard_max = max(4000, int(max_chunk_chars) * 2)
    refined: list[dict[str, Any]] = []
    for ch in chunks:
        text = ch.get("text") or ""
        if len(text) <= hard_max:
            refined.append(ch)
            continue
        meta = dict(ch.get("metadata") or {})
        start = 0
        part = int(meta.get("chunk_part") or 0)
        while start < len(text) and len(refined) < 500:
            end = min(len(text), start + hard_max)
            sub = text[start:end]
            sub_meta = dict(meta)
            sub_meta["chunk_part"] = part
            sub_meta["truncated"] = end < len(text)
            refined.append({"text": sub, "metadata": sub_meta})
            if end >= len(text):
                break
            start = end
            part += 1
    return sorted(refined, key=lambda c: (c["metadata"].get("lineno") or 0, c["metadata"].get("chunk_part") or 0, c["metadata"].get("name") or ""))


def analyze_file_symbols(
    path: Path, *, ast_cache: PythonAstCache | None = None,
) -> tuple[list[SymbolInfo], str | None]:
    """Return (symbols, error). Python uses AST; other supported languages use Tree-sitter when available."""
    suffix = path.suffix.lower()
    try:
        source = path.read_text(encoding="utf-8")
    except Exception as e:
        return [], f"read-error: {e}"

    # Disk cache keyed by content hash (best-effort).
    key = None
    try:
        from .repo_cache import _sha256_text, cache_get, cache_set
        key = _sha256_text(str(path) + "\0" + source)
        cached = cache_get("symbols", key)
        if isinstance(cached, dict) and "symbols" in cached:
            syms = [SymbolInfo(**item) for item in cached.get("symbols") or [] if isinstance(item, dict)]
            err = cached.get("error")
            return syms, (str(err) if err is not None else None)
    except Exception:
        key = None

    if suffix != ".py":
        # Multilingual default: Tree-sitter when available.
        try:
            from .tree_sitter_intel import chunk_with_tree_sitter

            chunks = chunk_with_tree_sitter(path, source)
        except Exception:
            chunks = []
        if chunks:
            symbols: list[SymbolInfo] = []
            for ch in chunks:
                md = ch.get("metadata") or {}
                name = md.get("name") or md.get("qualname")
                if not name:
                    continue
                symbols.append(SymbolInfo(
                    name=str(name),
                    kind=str(md.get("kind") or "symbol"),
                    lineno=int(md.get("lineno") or 1),
                    end_lineno=(int(md["end_lineno"]) if md.get("end_lineno") is not None else None),
                    docstring=None,
                    decorators=[],
                    qualname=(str(md.get("qualname")) if md.get("qualname") else str(name)),
                    parent_qualname=(str(md.get("parent_qualname")) if md.get("parent_qualname") else None),
                ))
            try:
                if key:
                    cache_set("symbols", key, {"symbols": [s.to_dict() for s in symbols], "error": None})
            except Exception:
                pass
            return symbols, None
        return [], "not-python"

    try:
        tree = parse_python(source, str(path), ast_cache=ast_cache)
    except (SyntaxError, ValueError) as exc:
        err = f"syntax-error: {_format_syntax_error(exc)}"
        try:
            if key:
                cache_set("symbols", key, {"symbols": [], "error": err})
        except Exception:
            pass
        return [], err
    except (RecursionError, MemoryError) as exc:
        err = _format_parse_error(exc)
        try:
            if key:
                cache_set("symbols", key, {"symbols": [], "error": err})
        except Exception:
            pass
        return [], err
    try:
        symbols = _symbols_from_tree(tree)
    except Exception as e:
        return [], f"parse-error: {e}"
    try:
        if key:
            cache_set("symbols", key, {"symbols": [s.to_dict() for s in symbols], "error": None})
    except Exception:
        pass
    return symbols, None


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


def _name_at_position(tree: ast.Module, line: int, column: int) -> str | None:
    best: tuple[int, int, str] | None = None  # (span, -prio, name)
    for node in ast.walk(tree):
        name = None
        nline = getattr(node, "lineno", None)
        ncol = getattr(node, "col_offset", None)
        nend = getattr(node, "end_col_offset", None)
        nendline = getattr(node, "end_lineno", nline)
        if not isinstance(nline, int) or not isinstance(ncol, int):
            continue
        if isinstance(node, ast.Name):
            name = node.id
            nend = nend if isinstance(nend, int) else ncol + len(name)
            nendline = nendline if isinstance(nendline, int) else nline
        elif isinstance(node, ast.Attribute):
            # resolve when cursor is on attribute name segment
            name = node.attr
            # approximate: attribute ends at end_col_offset; start near end-len(attr)
            if isinstance(nend, int):
                ncol_attr = max(ncol, nend - len(name))
                ncol, nendline = ncol_attr, nendline if isinstance(nendline, int) else nline
            else:
                continue
        elif isinstance(node, ast.arg):
            name = node.arg
            nend = nend if isinstance(nend, int) else ncol + len(name)
            nendline = nendline if isinstance(nendline, int) else nline
        else:
            continue
        if not isinstance(nend, int) or not isinstance(nendline, int):
            continue
        if (nline, ncol) <= (line, column) <= (nendline, nend):
            span = (nendline - nline) * 10000 + (nend - ncol)
            cand = (span, 0, name)
            if best is None or cand[0] < best[0]:
                best = cand
    return best[2] if best else None


def _collect_name_definitions(tree: ast.Module) -> list[dict[str, Any]]:
    defs: list[dict[str, Any]] = []
    scope_stack: list[str] = []

    def scope_name() -> str:
        return ".".join(scope_stack) if scope_stack else "<module>"

    def add(name: str, kind: str, lineno: int | None, col: int | None = None, *, extra: dict[str, Any] | None = None) -> None:
        if not name:
            return
        item = {
            "name": name,
            "kind": kind,
            "line": lineno,
            "column": col,
            "scope": scope_name(),
        }
        if extra:
            item.update(extra)
        defs.append(item)

    class V(ast.NodeVisitor):
        def visit_FunctionDef(self, node: ast.FunctionDef) -> None:  # noqa: N802
            add(node.name, "function", node.lineno, node.col_offset)
            scope_stack.append(node.name)
            for arg in [*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs]:
                add(arg.arg, "parameter", getattr(arg, "lineno", node.lineno), getattr(arg, "col_offset", None))
            if node.args.vararg:
                a = node.args.vararg
                add(a.arg, "parameter", getattr(a, "lineno", node.lineno), getattr(a, "col_offset", None))
            if node.args.kwarg:
                a = node.args.kwarg
                add(a.arg, "parameter", getattr(a, "lineno", node.lineno), getattr(a, "col_offset", None))
            self.generic_visit(node)
            scope_stack.pop()

        def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:  # noqa: N802
            self.visit_FunctionDef(node)  # type: ignore[arg-type]

        def visit_ClassDef(self, node: ast.ClassDef) -> None:  # noqa: N802
            add(node.name, "class", node.lineno, node.col_offset)
            scope_stack.append(node.name)
            self.generic_visit(node)
            scope_stack.pop()

        def visit_Import(self, node: ast.Import) -> None:  # noqa: N802
            for alias in node.names:
                name = alias.asname or alias.name.split(".")[0]
                add(name, "import", node.lineno, node.col_offset, extra={"imported": alias.name})

        def visit_ImportFrom(self, node: ast.ImportFrom) -> None:  # noqa: N802
            mod = "." * int(getattr(node, "level", 0) or 0) + (node.module or "")
            for alias in node.names:
                name = alias.asname or alias.name
                add(name, "import_from", node.lineno, node.col_offset, extra={"module": mod, "imported": alias.name})

        def visit_Assign(self, node: ast.Assign) -> None:  # noqa: N802
            for target in node.targets:
                for n in _target_names(target):
                    add(n[0], "assignment", n[1], n[2])
            self.generic_visit(node)

        def visit_AnnAssign(self, node: ast.AnnAssign) -> None:  # noqa: N802
            for n in _target_names(node.target):
                add(n[0], "assignment", n[1], n[2])
            self.generic_visit(node)

        def visit_NamedExpr(self, node: ast.NamedExpr) -> None:  # noqa: N802
            for n in _target_names(node.target):
                add(n[0], "assignment", n[1], n[2])
            self.generic_visit(node)

        def visit_For(self, node: ast.For) -> None:  # noqa: N802
            for n in _target_names(node.target):
                add(n[0], "assignment", n[1], n[2])
            self.generic_visit(node)

        def visit_AsyncFor(self, node: ast.AsyncFor) -> None:  # noqa: N802
            self.visit_For(node)  # type: ignore[arg-type]

        def visit_With(self, node: ast.With) -> None:  # noqa: N802
            for item in node.items:
                if item.optional_vars is not None:
                    for n in _target_names(item.optional_vars):
                        add(n[0], "assignment", n[1], n[2])
            self.generic_visit(node)

        def visit_AsyncWith(self, node: ast.AsyncWith) -> None:  # noqa: N802
            self.visit_With(node)  # type: ignore[arg-type]

    def _target_names(node: ast.AST) -> list[tuple[str, int | None, int | None]]:
        out: list[tuple[str, int | None, int | None]] = []
        if isinstance(node, ast.Name):
            out.append((node.id, getattr(node, "lineno", None), getattr(node, "col_offset", None)))
        elif isinstance(node, (ast.Tuple, ast.List)):
            for elt in node.elts:
                out.extend(_target_names(elt))
        elif isinstance(node, ast.Starred):
            out.extend(_target_names(node.value))
        return out

    V().visit(tree)
    return defs


def _scope_chain_for_line(scopes: list[dict[str, Any]], line: int) -> list[str]:
    # scopes come in preorder from symtable walk; pick deepest scope whose lineno <= line.
    # We approximate chain by tracking active nested scopes by name.
    chain: list[str] = ["<module>"]
    # Better: use symtable directly is hard here; approximate with scope names by type ordering.
    # We'll return module + any class/function scope whose lineno is <= line and nearest.
    candidates: list[tuple[int, str]] = []
    for s in scopes:
        ln = s.get("lineno")
        name = str(s.get("name") or "")
        stype = str(s.get("type") or "")
        if isinstance(ln, int) and ln <= line and stype in {"function", "class"}:
            candidates.append((ln, name))
    # Keep in source order; this is approximate but stable.
    for _, name in candidates:
        if name not in chain:
            chain.append(name)
    return chain


def _index_python_modules(repo_root: Path, max_files: int = 4000) -> dict[str, Path]:
    out: dict[str, Path] = {}
    root = repo_root.resolve()
    count = 0
    for p in sorted(root.rglob("*.py")):
        if count >= max_files:
            break
        count += 1
        rel = p.relative_to(root)
        if any(part.startswith('.') or part in {"__pycache__", ".venv", "venv", "node_modules"} for part in rel.parts):
            continue
        mod = ".".join(rel.with_suffix("").parts)
        out[mod] = p
        if rel.name == "__init__.py":
            out[".".join(rel.parent.parts)] = p
    return out


def _resolve_import_target(name: str, source: str, path: str, repo_root: Path | None) -> list[dict[str, Any]]:
    if repo_root is None:
        return []
    try:
        tree = parse_python(source, path)
    except Exception:
        return []
    imports: list[tuple[str, str, str | None]] = []  # (local_name, module, imported_name)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                local = alias.asname or alias.name.split(".")[0]
                imports.append((local, alias.name, None))
        elif isinstance(node, ast.ImportFrom):
            mod = "." * int(getattr(node, "level", 0) or 0) + (node.module or "")
            for alias in node.names:
                local = alias.asname or alias.name
                imports.append((local, mod, alias.name))
    matches = [i for i in imports if i[0] == name]
    if not matches:
        return []
    mod_index = _index_python_modules(repo_root)
    out: list[dict[str, Any]] = []
    root = repo_root.resolve()
    for _local, mod, imported in matches:
        candidates: list[Path] = []
        # direct module match
        if mod in mod_index:
            candidates.append(mod_index[mod])
        # relative import from file
        if mod.startswith('.'):
            base = (root / Path(path)).resolve().parent if path != "<string>" else root
            dots = len(mod) - len(mod.lstrip('.'))
            tail = mod.lstrip('.')
            target = base
            for _ in range(max(0, dots - 1)):
                target = target.parent
            if tail:
                for part in tail.split('.'):
                    target = target / part
            for cand in [target.with_suffix('.py'), target / '__init__.py']:
                if cand.exists():
                    candidates.append(cand.resolve())
        # also try package prefix for absolute
        if not candidates and imported:
            # from pkg.mod import name -> look in pkg.mod
            pass
        for cand in candidates:
            try:
                src2 = cand.read_text(encoding='utf-8')
                tree2 = parse_python(src2, str(cand))
            except Exception:
                continue
            sym = imported or (name if imported is None else name)
            # if "import x" and name is x, point to module file
            if imported is None:
                try:
                    rp = cand.relative_to(root).as_posix()
                except Exception:
                    rp = str(cand)
                out.append({"name": name, "kind": "module", "line": 1, "column": 0, "scope": "<module>", "module_path": rp, "resolver": "stdlib-cross-file"})
                continue
            for node, qualname, _parent in _declarations(tree2):
                if node.name == sym:
                    try:
                        rp = cand.relative_to(root).as_posix()
                    except Exception:
                        rp = str(cand)
                    out.append({"name": sym, "kind": type(node).__name__, "line": node.lineno, "column": node.col_offset, "scope": "<module>", "module_path": rp, "qualname": qualname, "resolver": "stdlib-cross-file"})
            # module-level assignment/import target
            if not any(d.get("name") == sym for d in out):
                for n in ast.walk(tree2):
                    if isinstance(n, (ast.Assign, ast.AnnAssign)):
                        targets = n.targets if isinstance(n, ast.Assign) else [n.target]
                        for tnode in targets:
                            if isinstance(tnode, ast.Name) and tnode.id == sym:
                                try:
                                    rp = cand.relative_to(root).as_posix()
                                except Exception:
                                    rp = str(cand)
                                out.append({"name": sym, "kind": "assignment", "line": getattr(tnode,'lineno',1), "column": getattr(tnode,'col_offset',0), "scope": "<module>", "module_path": rp, "resolver": "stdlib-cross-file"})
    seen = set()
    unique = []
    for declaration in out:
        key = tuple(declaration.get(field) for field in ("module_path", "line", "column", "name", "kind"))
        if key in seen:
            continue
        seen.add(key)
        unique.append(declaration)
    return unique[:20]


def resolve_python_name_in_file(
    source: str,
    path: str = "<string>",
    line: int = 1,
    column: int = 0,
    *,
    name: str | None = None,
    max_results: int = 20,
    repo_root: Path | None = None,
) -> dict[str, Any]:
    """Resolve a Python name in the same file using stdlib AST + symtable (best-effort)."""
    tree = parse_python(source, path)
    source = source.removeprefix("\ufeff")
    ident = name or _name_at_position(tree, max(1, int(line)), max(0, int(column)))
    if not ident:
        return {
            "status": "ok",
            "path": path,
            "line": line,
            "column": column,
            "name": None,
            "definitions": [],
            "resolver": "stdlib-symtable",
            "note": "No identifier found at position.",
        }

    defs = _collect_name_definitions(tree)
    scopes = _symtable_scopes(source, path)
    chain = _scope_chain_for_line(scopes, max(1, int(line)))
    # Prefer definitions in deepest matching scope, then enclosing, then module.
    scope_rank = {s: i for i, s in enumerate(chain)}
    matches = [d for d in defs if d.get("name") == ident]
    def _rank(d: dict[str, Any]) -> tuple[int, int]:
        sc = str(d.get("scope") or "<module>")
        # exact scope or module fallback
        if sc in scope_rank:
            return (-scope_rank[sc], int(d.get("line") or 0))
        # allow class/function scope prefix match
        for i in range(len(chain) - 1, -1, -1):
            if sc == chain[i] or sc.endswith("." + chain[i]) or chain[i].endswith("." + sc):
                return (-i, int(d.get("line") or 0))
        return (1, int(d.get("line") or 0))  # other scopes last
    matches.sort(key=_rank)
    # Deduplicate by (kind,line,column,scope)
    seen = set()
    out = []
    for d in matches:
        key = (d.get("kind"), d.get("line"), d.get("column"), d.get("scope"))
        if key in seen:
            continue
        seen.add(key)
        out.append(d)
        if len(out) >= max(1, min(int(max_results), 100)):
            break
    resolver = "stdlib-symtable"
    note = "Best-effort same-file resolution using stdlib AST + symtable. Use jedi/LSP for cross-file or type-aware resolution."
    if repo_root is not None and ident:
        try:
            cross = _resolve_import_target(ident, source, path, repo_root)
        except Exception:
            cross = []
        if cross:
            seen2 = {(d.get("kind"), d.get("line"), d.get("column"), d.get("scope"), d.get("module_path")) for d in out}
            for d in cross:
                k=(d.get("kind"), d.get("line"), d.get("column"), d.get("scope"), d.get("module_path"))
                if k in seen2:
                    continue
                seen2.add(k)
                out.append(d)
                if len(out) >= max(1, min(int(max_results), 100)):
                    break
            resolver = "stdlib-symtable+cross-file"
            note = "Best-effort same-file + cross-file import resolution using stdlib AST/symtable. Use jedi/LSP for type-aware resolution."
    return {
        "status": "ok" if out else "not_found",
        "path": path,
        "line": line,
        "column": column,
        "name": ident,
        "definitions": out,
        "resolver": resolver,
        "scope_chain": chain,
        "note": note,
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
