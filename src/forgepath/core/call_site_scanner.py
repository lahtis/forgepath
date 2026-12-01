"""AST-based Python call-site scanning (stdlib only, no code execution/import).

Finds configured function/API call sites, extracts literal arguments, and reports
dynamic/unresolvable arguments with reason codes instead of raising.
"""

from __future__ import annotations

import ast
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

DEFAULT_IGNORE_DIRS = {
    ".git",
    ".hg",
    ".svn",
    ".venv",
    "venv",
    "__pycache__",
    "node_modules",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".tox",
    "dist",
    "build",
}


@dataclass(frozen=True)
class CallSpec:
    """What calls to find and which arguments to extract."""

    name: str
    positional: tuple[int, ...] = ()
    keywords: tuple[str, ...] = ()
    label: str = ""

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> CallSpec:
        name = str(data.get("name") or "").strip()
        if not name:
            raise ValueError("CallSpec.name is required")
        positional_raw = data.get("positional", data.get("args", ())) or ()
        keywords_raw = data.get("keywords", data.get("kwargs", ())) or ()
        if isinstance(positional_raw, int):
            positional_raw = (positional_raw,)
        if isinstance(keywords_raw, str):
            keywords_raw = (keywords_raw,)
        positional = tuple(int(x) for x in positional_raw)
        keywords = tuple(str(x) for x in keywords_raw)
        label = str(data.get("label") or name)
        return cls(name=name, positional=positional, keywords=keywords, label=label)


@dataclass(frozen=True)
class DynamicArg:
    name: str
    reason: str
    detail: str = ""

    def to_dict(self) -> dict[str, Any]:
        out = {"name": self.name, "reason": self.reason}
        if self.detail:
            out["detail"] = self.detail
        return out


@dataclass(frozen=True)
class CallMatch:
    file: str
    lineno: int
    col: int
    end_lineno: int
    end_col: int
    call_name: str
    matched_spec: str
    matched_label: str
    literals: dict[str, Any] = field(default_factory=dict)
    dynamic: tuple[DynamicArg, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "file": self.file,
            "lineno": self.lineno,
            "col": self.col,
            "end_lineno": self.end_lineno,
            "end_col": self.end_col,
            "call_name": self.call_name,
            "matched_spec": self.matched_spec,
            "matched_label": self.matched_label,
            "literals": dict(self.literals),
            "dynamic": [d.to_dict() for d in self.dynamic],
        }


@dataclass(frozen=True)
class ScanError:
    file: str
    kind: str  # read_error | decode_error | syntax_error | scan_error
    message: str
    lineno: int | None = None
    col: int | None = None

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"file": self.file, "kind": self.kind, "message": self.message}
        if self.lineno is not None:
            out["lineno"] = self.lineno
        if self.col is not None:
            out["col"] = self.col
        return out


@dataclass
class ScanResult:
    matches: list[CallMatch] = field(default_factory=list)
    errors: list[ScanError] = field(default_factory=list)
    scanned_files: int = 0
    skipped_dirs: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "scanned_files": self.scanned_files,
            "matches": [m.to_dict() for m in self.matches],
            "errors": [e.to_dict() for e in self.errors],
            "skipped_dirs": list(self.skipped_dirs),
            "summary": {
                "match_count": len(self.matches),
                "error_count": len(self.errors),
                "files_with_matches": len({m.file for m in self.matches}),
                "dynamic_arg_count": sum(len(m.dynamic) for m in self.matches),
            },
        }


def _call_name(node: ast.Call) -> str | None:
    func = node.func
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        parts: list[str] = [func.attr]
        cur = func.value
        while isinstance(cur, ast.Attribute):
            parts.append(cur.attr)
            cur = cur.value
        if isinstance(cur, ast.Name):
            parts.append(cur.id)
        elif isinstance(cur, ast.Call):
            # e.g. factory().run - include call marker? keep simple
            parts.append("<call>")
        else:
            parts.append(type(cur).__name__.lower())
        return ".".join(reversed(parts))
    return None


def _matches_spec(call_name: str, spec_name: str) -> bool:
    if call_name == spec_name:
        return True
    # Suffix match: obj.func matches func/spec suffix like "obj.func" or "func"
    if call_name.endswith("." + spec_name):
        return True
    return False


def _literal_value(node: ast.AST) -> tuple[bool, Any, str | None]:
    """Return (is_literal, value, dynamic_reason)."""
    if isinstance(node, ast.Constant):
        return True, node.value, None
    # Python <3.8 compat not needed (3.11+), but keep safe
    if isinstance(node, ast.JoinedStr):
        return False, None, "f_string"
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Mod)):
        # likely string concat or format
        if isinstance(node.op, ast.Add):
            return False, None, "concatenation"
        return False, None, "format"
    if isinstance(node, ast.Name):
        return False, None, "variable"
    if isinstance(node, ast.Attribute):
        return False, None, "attribute"
    if isinstance(node, ast.Call):
        return False, None, "function_call"
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        vals = []
        for elt in node.elts:
            ok, v, reason = _literal_value(elt)
            if not ok:
                return False, None, reason or "non_literal_container"
            vals.append(v)
        if isinstance(node, ast.Tuple):
            return True, tuple(vals), None
        if isinstance(node, ast.Set):
            try:
                return True, set(vals), None
            except TypeError:
                return True, vals, None
        return True, vals, None
    if isinstance(node, ast.Dict):
        out: dict[Any, Any] = {}
        for k_node, v_node in zip(node.keys, node.values, strict=True):
            if k_node is None or v_node is None:
                return False, None, "non_literal_dict"
            ok_k, k, reason_k = _literal_value(k_node)
            if not ok_k:
                return False, None, reason_k or "non_literal_dict_key"
            ok_v, v, reason_v = _literal_value(v_node)
            if not ok_v:
                return False, None, reason_v or "non_literal_dict_value"
            try:
                out[k] = v
            except TypeError:
                return False, None, "unhashable_dict_key"
        return True, out, None
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub, ast.Invert, ast.Not)):
        ok, v, reason = _literal_value(node.operand)
        if not ok:
            return False, None, reason
        try:
            if isinstance(node.op, ast.UAdd):
                return True, +v, None
            if isinstance(node.op, ast.USub):
                return True, -v, None
            if isinstance(node.op, ast.Invert):
                return True, ~v, None
            if isinstance(node.op, ast.Not):
                return True, not v, None
        except Exception:
            return False, None, "non_literal_unary"
    if isinstance(node, ast.Starred):
        return False, None, "starred"
    if isinstance(node, (ast.Subscript, ast.Slice)):
        return False, None, "subscript"
    if isinstance(node, (ast.Lambda, ast.IfExp, ast.ListComp, ast.DictComp, ast.SetComp, ast.GeneratorExp)):
        return False, None, "expression"
    return False, None, type(node).__name__.lower()


def _extract_arg(node: ast.Call, *, pos: int | None = None, kw: str | None = None) -> tuple[str, bool, Any, str | None]:
    if kw is not None:
        name = kw
        for keyword in node.keywords:
            if keyword.arg == kw:
                ok, value, reason = _literal_value(keyword.value)
                return name, ok, value, reason
        # Maybe passed positionally? caller can specify both; we only check kw here.
        return name, False, None, "missing_argument"
    if pos is None:
        raise ValueError("A positional index or keyword is required.")
    name = f"arg{pos}"
    args = list(node.args)
    if pos < len(args):
        ok, value, reason = _literal_value(args[pos])
        return name, ok, value, reason
    # could be in keywords - but positional extraction requested
    return name, False, None, "missing_argument"


def scan_source(
    source: str,
    specs: Sequence[CallSpec | Mapping[str, Any]],
    *,
    file: str = "<string>",
) -> tuple[list[CallMatch], list[ScanError]]:
    norm_specs = [s if isinstance(s, CallSpec) else CallSpec.from_dict(s) for s in specs]
    try:
        tree = ast.parse(source, filename=file)
    except SyntaxError as e:
        return [], [ScanError(file=file, kind="syntax_error", message=e.msg or "syntax error", lineno=e.lineno, col=e.offset)]
    except Exception as e:
        return [], [ScanError(file=file, kind="scan_error", message=str(e))]

    matches: list[CallMatch] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        call_name = _call_name(node)
        if not call_name:
            continue
        for spec in norm_specs:
            if not _matches_spec(call_name, spec.name):
                continue
            literals: dict[str, Any] = {}
            dynamic: list[DynamicArg] = []
            seen: set[str] = set()
            for pos in spec.positional:
                n, ok, value, reason = _extract_arg(node, pos=pos)
                if n in seen:
                    continue
                seen.add(n)
                if ok:
                    literals[n] = value
                else:
                    dynamic.append(DynamicArg(name=n, reason=reason or "dynamic", detail=type(node.args[pos]).__name__ if pos < len(node.args) else ""))
            for kw in spec.keywords:
                n, ok, value, reason = _extract_arg(node, kw=kw)
                if n in seen:
                    # keyword takes precedence if both specified; keep first? avoid dup
                    continue
                seen.add(n)
                if ok:
                    literals[n] = value
                else:
                    detail = ""
                    for keyword in node.keywords:
                        if keyword.arg == kw:
                            detail = type(keyword.value).__name__
                            break
                    dynamic.append(DynamicArg(name=n, reason=reason or "dynamic", detail=detail))
            matches.append(
                CallMatch(
                    file=file,
                    lineno=int(getattr(node, "lineno", 0) or 0),
                    col=int(getattr(node, "col_offset", 0) or 0),
                    end_lineno=int(getattr(node, "end_lineno", 0) or 0),
                    end_col=int(getattr(node, "end_col_offset", 0) or 0),
                    call_name=call_name,
                    matched_spec=spec.name,
                    matched_label=spec.label,
                    literals=literals,
                    dynamic=tuple(dynamic),
                )
            )
    matches.sort(key=lambda m: (m.file, m.lineno, m.col, m.end_lineno, m.end_col, m.call_name, m.matched_spec))
    return matches, []


def scan_file(path: str | Path, specs: Sequence[CallSpec | Mapping[str, Any]]) -> tuple[list[CallMatch], list[ScanError]]:
    p = Path(path)
    try:
        source = p.read_text(encoding="utf-8")
    except UnicodeDecodeError as e:
        return [], [ScanError(file=str(p), kind="decode_error", message=str(e))]
    except Exception as e:
        return [], [ScanError(file=str(p), kind="read_error", message=str(e))]
    return scan_source(source, specs, file=str(p))


def _iter_python_files(
    root: Path,
    *,
    ignore_dirs: set[str],
    include_globs: Sequence[str] | None = None,
) -> tuple[list[Path], list[str]]:
    files: list[Path] = []
    skipped: list[str] = []
    # Deterministic walk
    def walk(dir_path: Path) -> None:
        try:
            entries = sorted(dir_path.iterdir(), key=lambda x: x.name)
        except Exception:
            return
        for entry in entries:
            name = entry.name
            if entry.is_dir():
                if name in ignore_dirs:
                    rel = str(entry.relative_to(root)) if entry.is_relative_to(root) else str(entry)
                    skipped.append(rel)
                    continue
                walk(entry)
            elif entry.is_file() and entry.suffix == ".py":
                rel = entry.relative_to(root).as_posix()
                if include_globs:
                    import fnmatch
                    if not any(fnmatch.fnmatch(rel, g) for g in include_globs):
                        continue
                files.append(entry)

    walk(root)
    skipped = sorted(set(skipped))
    return files, skipped


def scan_paths(
    paths: Sequence[str | Path],
    specs: Sequence[CallSpec | Mapping[str, Any]],
    *,
    ignore_dirs: Iterable[str] | None = None,
    include_globs: Sequence[str] | None = None,
) -> ScanResult:
    ignore = set(ignore_dirs) if ignore_dirs is not None else set(DEFAULT_IGNORE_DIRS)
    norm_specs = [s if isinstance(s, CallSpec) else CallSpec.from_dict(s) for s in specs]
    result = ScanResult()
    seen_files: set[str] = set()
    file_list: list[Path] = []

    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            files, skipped = _iter_python_files(p, ignore_dirs=ignore, include_globs=include_globs)
            result.skipped_dirs.extend(skipped)
            file_list.extend(files)
        elif p.is_file():
            if p.suffix == ".py":
                file_list.append(p)
        else:
            result.errors.append(ScanError(file=str(p), kind="read_error", message="path does not exist"))

    # Deterministic file order
    unique_files = []
    for f in sorted(file_list, key=lambda x: str(x)):
        sf = str(f)
        if sf in seen_files:
            continue
        seen_files.add(sf)
        unique_files.append(f)

    result.skipped_dirs = sorted(set(result.skipped_dirs))
    for f in unique_files:
        matches, errors = scan_file(f, norm_specs)
        result.matches.extend(matches)
        result.errors.extend(errors)
        result.scanned_files += 1

    result.matches.sort(key=lambda m: (m.file, m.lineno, m.col, m.end_lineno, m.end_col, m.call_name, m.matched_spec))
    result.errors.sort(key=lambda e: (e.file, e.lineno or 0, e.col or 0, e.kind, e.message))
    return result


def merge_results(results: Sequence[ScanResult]) -> ScanResult:
    merged = ScanResult()
    seen_match: set[tuple[Any, ...]] = set()
    seen_error: set[tuple[Any, ...]] = set()
    for r in results:
        merged.scanned_files += r.scanned_files
        merged.skipped_dirs.extend(r.skipped_dirs)
        for m in r.matches:
            key = (m.file, m.lineno, m.col, m.end_lineno, m.end_col, m.call_name, m.matched_spec, str(m.literals), str(m.dynamic))
            if key in seen_match:
                continue
            seen_match.add(key)
            merged.matches.append(m)
        for e in r.errors:
            key = (e.file, e.kind, e.message, e.lineno, e.col)
            if key in seen_error:
                continue
            seen_error.add(key)
            merged.errors.append(e)
    merged.skipped_dirs = sorted(set(merged.skipped_dirs))
    merged.matches.sort(key=lambda m: (m.file, m.lineno, m.col, m.end_lineno, m.end_col, m.call_name, m.matched_spec))
    merged.errors.sort(key=lambda e: (e.file, e.lineno or 0, e.col or 0, e.kind, e.message))
    return merged


def find_conflicts(matches: Sequence[CallMatch], *, key_fields: Sequence[str] = ("file", "matched_spec")) -> list[dict[str, Any]]:
    """Detect conflicting literal values extracted for the same logical key.

    Default key groups by (file, matched_spec). Caller can pass key_fields from
    literal names (e.g. ["arg0"]) to group semantically.
    """
    groups: dict[tuple[Any, ...], list[CallMatch]] = {}
    for m in matches:
        key_parts = []
        for k in key_fields:
            if k in ("file", "matched_spec", "matched_label", "call_name"):
                key_parts.append(getattr(m, k))
            else:
                key_parts.append(m.literals.get(k))
        groups.setdefault(tuple(key_parts), []).append(m)

    conflicts = []
    for key, group in groups.items():
        if len(group) < 2:
            continue
        # conflict if same literal arg name has different values
        literal_names = sorted({name for m in group for name in m.literals.keys()})
        for name in literal_names:
            values = []
            seen_vals: set[str] = set()
            for m in group:
                if name not in m.literals:
                    continue
                v = m.literals[name]
                sv = repr(v)
                if sv not in seen_vals:
                    seen_vals.add(sv)
                    values.append(v)
            if len(values) > 1:
                conflicts.append(
                    {
                        "key": list(key),
                        "key_fields": list(key_fields),
                        "arg": name,
                        "values": values,
                        "locations": [
                            {"file": m.file, "lineno": m.lineno, "col": m.col, "call_name": m.call_name}
                            for m in group
                            if name in m.literals
                        ],
                    }
                )
    conflicts.sort(key=lambda c: (str(c.get("key")), str(c.get("arg"))))
    return conflicts
