import ast
import re
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from fnmatch import fnmatch
from pathlib import Path

from .atlas import find_related_files
from .code_intel import PythonAstCache, parse_python
from .python_graph import Import, ModuleFacts, PythonGraph, build_python_graph, collect_facts
from .repo_cache import cache_get, cache_set, fingerprint_for_files

DEFAULT_IGNORE_DIRS = {
    "scratch",
    ".git", "__pycache__", "venv", ".venv", "env", "build", "dist",
    "node_modules", ".mypy_cache", ".pytest_cache", ".ruff_cache",
}
DEFAULT_IGNORE_GLOBS = {
    "*.png", "*.jpg", "*.jpeg", "*.gif", "*.ico", "*.pdf", "*.zip", "*.gz",
    "*.tar", "*.whl", "*.pyc", "*.pyo", "*.so", "*.dylib", "*.dll", "*.exe",
    "*.sqlite", "*.sqlite3", "*.db",
}


@dataclass
class RepoMap:
    summary: str
    file_count: int
    python_file_count: int = 0
    python_graph: PythonGraph | None = None


def _is_binary_path(path: Path) -> bool:
    try:
        with path.open("rb") as f:
            chunk = f.read(2048)
        if b"\x00" in chunk:
            return True
        # Heuristic: a high proportion of non-text bytes
        if not chunk:
            return False
        text_chars = bytearray({7, 8, 9, 10, 12, 13, 27} | set(range(0x20, 0x100)))
        nontext = sum(b not in text_chars for b in chunk)
        return (nontext / len(chunk)) > 0.30
    except Exception:
        return True


def _should_ignore(rel: Path, ignore_dirs: set[str], ignore_globs: set[str]) -> bool:
    parts = rel.parts
    if any(p in ignore_dirs or p.startswith(".") for p in parts[:-1]):
        return True
    name = rel.name
    if name.startswith("."):
        # Skip hidden files.
        return True
    return any(fnmatch(name, g) or fnmatch(str(rel), g) for g in ignore_globs)


def _git_tracked_and_unignored(root: Path) -> list[Path] | None:
    """Best-effort .gitignore-aware file list. Returns None when git is unavailable/not a repo."""
    if not (root / ".git").exists():
        return None
    try:
        res = subprocess.run(
            ["git", "-C", str(root), "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
            capture_output=True,
            text=True,
            timeout=30,
        )
        if res.returncode != 0:
            return None
        out: list[Path] = []
        for part in res.stdout.split("\0"):
            part = part.strip()
            if not part:
                continue
            out.append(root / part)
        return out
    except Exception:
        return None


def _format_func_sig(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    prefix = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
    try:
        args = ast.unparse(node.args)
        returns = f" -> {ast.unparse(node.returns)}" if node.returns else ""
    except Exception:
        args = "..."
        returns = ""
    doc = ast.get_docstring(node)
    doc_line = f"  # {doc.splitlines()[0]}" if doc else ""
    return f"{prefix} {node.name}({args}){returns}{doc_line}"


def _lightweight_summary(path: Path, rel: Path) -> str:
    try:
        size = path.stat().st_size
    except Exception:
        size = -1
    hint = ""
    suffix = path.suffix.lower()
    try:
        if suffix in {".md", ".txt", ".rst", ".toml", ".yaml", ".yml", ".json", ".ini", ".cfg", ".js", ".ts", ".tsx", ".jsx", ".go", ".rs", ".java", ".c", ".cpp", ".h", ".hpp", ".sh"}:
            text = path.read_text(encoding="utf-8", errors="ignore")
            for line in text.splitlines():
                s = line.strip()
                if s:
                    hint = f" | hint: {s[:80]}"
                    break
    except Exception:
        pass
    size_str = f"{size}B" if size >= 0 else "?B"
    return f"FILE: {rel} ({size_str}){hint}"


def _facts_to_dict(facts: dict[str, ModuleFacts]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for rel, mf in facts.items():
        out[rel] = {
            "definitions": sorted(mf.definitions),
            "imports": [
                {"module": i.module, "line": i.line, "level": i.level, "member": i.member}
                for i in mf.imports
            ],
            "calls": [{"parts": list(parts), "line": line} for parts, line in mf.calls],
            "bindings": {
                name: {
                    "import": {"module": imp.module, "line": imp.line, "level": imp.level, "member": imp.member},
                    "prefix": list(prefix),
                }
                for name, (imp, prefix) in mf.bindings.items()
            },
            "wildcard": bool(mf.wildcard),
        }
    return out


def _facts_from_dict(data: dict[str, dict]) -> dict[str, ModuleFacts]:
    out: dict[str, ModuleFacts] = {}
    for rel, mf in (data or {}).items():
        if not isinstance(mf, dict):
            continue
        imports = []
        for i in mf.get("imports") or []:
            if not isinstance(i, dict):
                continue
            imports.append(Import(i.get("module") or "", int(i.get("line") or 0), int(i.get("level") or 0), i.get("member")))
        calls = []
        for c in mf.get("calls") or []:
            if not isinstance(c, dict):
                continue
            parts = tuple(str(p) for p in (c.get("parts") or []) if isinstance(p, str))
            if parts:
                calls.append((parts, int(c.get("line") or 0)))
        bindings = {}
        for name, b in (mf.get("bindings") or {}).items():
            if not isinstance(name, str) or not isinstance(b, dict):
                continue
            imp = b.get("import") or {}
            if not isinstance(imp, dict):
                continue
            prefix = tuple(str(p) for p in (b.get("prefix") or []) if isinstance(p, str))
            bindings[name] = (Import(imp.get("module") or "", int(imp.get("line") or 0), int(imp.get("level") or 0), imp.get("member")), prefix)
        defs = {str(x) for x in (mf.get("definitions") or []) if isinstance(x, str)}
        out[rel] = ModuleFacts(definitions=defs, imports=imports, calls=calls, bindings=bindings, wildcard=bool(mf.get("wildcard")))
    return out


def build_repo_map(
    repo_path: Path,
    ignore_dirs: set[str] | None = None,
    ignore_globs: set[str] | None = None,
    max_file_bytes: int = 200_000,
    *,
    ast_cache: PythonAstCache | None = None,
    max_summary_chars: int | None = 2_000_000,
) -> RepoMap:
    """
    Build a compact project map with Python AST summaries and file metadata.
    Skip binary and oversized files.
    """
    if ignore_dirs is None:
        ignore_dirs = set(DEFAULT_IGNORE_DIRS)
    if ignore_globs is None:
        ignore_globs = set(DEFAULT_IGNORE_GLOBS)

    root = repo_path.resolve()
    candidates = _git_tracked_and_unignored(root)
    paths = sorted(candidates) if candidates is not None else sorted(root.rglob("*"))

    # First pass: collect metadata for cache key (cheap stat only).
    selected: list[tuple[Path, Path, int, int]] = []  # (path, rel, size, mtime_ns)
    for path in paths:
        try:
            rel = path.relative_to(root)
        except Exception:
            continue
        if _should_ignore(rel, ignore_dirs, ignore_globs):
            continue
        try:
            if not path.is_file() or (path.is_symlink() and not path.resolve().is_relative_to(root)):
                continue
            st = path.stat()
        except (OSError, RuntimeError):
            continue
        selected.append((path, rel, int(st.st_size), int(getattr(st, "st_mtime_ns", int(st.st_mtime * 1e9)))))

    key = fingerprint_for_files(
        [("cfg", max_file_bytes, int(max_summary_chars or 0))]
        + [(f"ignore:{','.join(sorted(ignore_dirs))}|{','.join(sorted(ignore_globs))}", 0, 0)]
        + [(rel.as_posix(), size, mtime_ns) for _, rel, size, mtime_ns in selected]
    )
    cached = cache_get("repo_map", key)
    if isinstance(cached, dict):
        try:
            facts = _facts_from_dict(cached.get("python_facts") or {})
            return RepoMap(
                summary=str(cached.get("summary") or ""),
                file_count=int(cached.get("file_count") or 0),
                python_file_count=int(cached.get("python_file_count") or 0),
                python_graph=build_python_graph(facts),
            )
        except Exception:
            pass

    lines: list[str] = []
    file_count = 0
    python_file_count = 0
    python_facts = {}
    summary_chars = 0
    summary_truncated = False

    def _add_line(line: str) -> None:
        nonlocal summary_chars, summary_truncated
        if max_summary_chars is not None and summary_chars >= max_summary_chars:
            summary_truncated = True
            return
        lines.append(line)
        summary_chars += len(line) + 1
        if max_summary_chars is not None and summary_chars > max_summary_chars:
            summary_truncated = True

    for path, rel, size, _mtime_ns in selected:
        if size > max_file_bytes:
            _add_line(f"FILE: {rel} ({size}B, skipped: too large)")
            file_count += 1
            continue
        if _is_binary_path(path):
            _add_line(f"FILE: {rel} ({size}B, skipped: binary)")
            file_count += 1
            continue

        file_count += 1
        suffix = path.suffix.lower()
        if suffix == ".py":
            python_file_count += 1
            _add_line(f"FILE: {rel}")
            try:
                source = path.read_text(encoding="utf-8")
                tree = parse_python(source, str(path), ast_cache=ast_cache)
            except Exception as e:
                _add_line(f"  [Parse error: {e}]")
                continue
            try:
                python_facts[rel.as_posix()] = collect_facts(tree)
            except RecursionError:
                pass
            for node in tree.body:
                if isinstance(node, ast.ClassDef):
                    try:
                        bases = [ast.unparse(b) for b in node.bases]
                    except Exception:
                        bases = []
                    base_str = f"({', '.join(bases)})" if bases else ""
                    _add_line(f"  class {node.name}{base_str}:")
                    for item in node.body:
                        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                            _add_line(f"    {_format_func_sig(item)}")
                elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    _add_line(f"  {_format_func_sig(node)}")
        else:
            # Multilingual default: try Tree-sitter symbols when available.
            ts_symbols = []
            if suffix in {".rs", ".js", ".jsx", ".ts", ".tsx", ".go", ".c", ".h", ".cpp", ".cc", ".cxx", ".hpp"}:
                try:
                    from .tree_sitter_intel import chunk_with_tree_sitter
                    source = path.read_text(encoding="utf-8", errors="replace")
                    for ch in chunk_with_tree_sitter(path, source)[:30]:
                        md = ch.get("metadata") or {}
                        name = md.get("name") or md.get("qualname")
                        kind = md.get("kind") or "symbol"
                        if name:
                            ts_symbols.append((str(kind), str(name), md.get("lineno")))
                except Exception:
                    ts_symbols = []
            if ts_symbols:
                _add_line(f"FILE: {rel}")
                for kind, name, lineno in ts_symbols:
                    _add_line(f"  {kind} {name}" + (f" (line {lineno})" if lineno else ""))
            else:
                _add_line(_lightweight_summary(path, rel))

    if summary_truncated:
        lines.append("... (repo map truncated during scan)")
    summary = "\n".join(lines)
    cache_set("repo_map", key, {
        "summary": summary,
        "file_count": file_count,
        "python_file_count": python_file_count,
        "python_facts": _facts_to_dict(python_facts),
    })
    return RepoMap(
        summary=summary, file_count=file_count, python_file_count=python_file_count,
        python_graph=build_python_graph(python_facts),
    )


def _truncate_with_focus(content: str, max_chars: int, keywords: list[str]) -> tuple[str, list[list[int]], list[list[int]]]:
    lines = content.splitlines()
    total = len(lines)
    full_ranges = [[1, total]] if total else []

    def _omitted(included: list[list[int]]) -> list[list[int]]:
        if not total:
            return []
        out: list[list[int]] = []
        cursor = 1
        for a, b in included:
            if a > cursor:
                out.append([cursor, a - 1])
            cursor = max(cursor, b + 1)
        if cursor <= total:
            out.append([cursor, total])
        return out

    if len(content) <= max_chars:
        return content, full_ranges, []

    marker = "\n... (file truncated) ...\n"
    if not keywords:
        keep = max(0, max_chars - len(marker))
        head = content[:keep]
        kept_lines = head.count("\n") + (1 if head and not head.endswith("\n") else 0)
        kept_lines = min(total, max(1, kept_lines))
        included = [[1, kept_lines]]
        return head + marker, included, _omitted(included)

    if not lines:
        return content[:max_chars], [], []

    lowered = [line.casefold() for line in lines]
    hit_indexes = [i for i, line in enumerate(lowered) if any(k in line for k in keywords)]
    if not hit_indexes:
        keep = max(0, max_chars - len(marker))
        head = content[:keep]
        kept_lines = min(total, max(1, head.count("\n") + 1))
        included = [[1, kept_lines]]
        return head + marker, included, _omitted(included)

    def _enclosing_block(index: int) -> tuple[int, int]:
        # Expand to a nearby Python def/class block when possible; else a line window.
        start_i = max(0, index - 5)
        end_i = min(len(lines), index + 20)
        indent = len(lines[index]) - len(lines[index].lstrip(" "))
        for j in range(index, -1, -1):
            stripped = lines[j].lstrip(" ")
            if stripped.startswith(("def ", "class ", "async def ")):
                def_indent = len(lines[j]) - len(stripped)
                if def_indent <= indent:
                    start_i = j
                    k = j - 1
                    while k >= 0 and lines[k].lstrip(" ").startswith(("@", "#")):
                        start_i = k
                        k -= 1
                    end_i = len(lines)
                    for m in range(j + 1, len(lines)):
                        sline = lines[m]
                        st = sline.lstrip(" ")
                        if not st or st.startswith("#"):
                            continue
                        m_indent = len(sline) - len(st)
                        if m_indent <= def_indent and st.startswith(("def ", "class ", "async def ")):
                            end_i = m
                            break
                    return start_i, min(len(lines), end_i)
        return start_i, end_i

    # Small header (imports/module doc) is useful context.
    header_end = 0
    for i, line in enumerate(lines[:40]):
        st = line.strip()
        if i > 0 and st.startswith(("def ", "class ", "async def ")):
            break
        if st == "" and i > 12:
            header_end = i + 1
            break
        header_end = i + 1
    header_end = min(header_end, 20)

    windows: list[tuple[int, int, int]] = []
    if header_end > 0:
        windows.append((0, header_end, 0))
    for hit in hit_indexes:
        start_i, end_i = _enclosing_block(hit)
        score = sum(1 for h in hit_indexes if start_i <= h < end_i) * 10 + (1 if hit == hit_indexes[-1] else 0)
        windows.append((start_i, end_i, score))

    windows.sort(key=lambda x: (x[0], x[1]))
    merged: list[tuple[int, int, int]] = []
    for start_i, end_i, score in windows:
        if not merged or start_i > merged[-1][1] + 2:
            merged.append((start_i, end_i, score))
        else:
            pstart, pend, pscore = merged[-1]
            merged[-1] = (pstart, max(pend, end_i), max(pscore, score))

    last = hit_indexes[-1]
    must_keep = None
    for w in merged:
        if w[0] <= last < w[1]:
            must_keep = w
            break

    def _render(selected: list[tuple[int, int, int]]) -> str:
        selected = sorted(selected, key=lambda x: x[0])
        parts: list[str] = []
        prev = 0
        for i, (start_i, end_i, _score) in enumerate(selected):
            if i > 0 and start_i > prev:
                parts.append(marker.rstrip("\n"))
            parts.extend(lines[start_i:end_i])
            prev = end_i
        text = "\n".join(parts)
        if len(text) > max_chars:
            if must_keep is not None and len(selected) > 1:
                tail_block = "\n".join(lines[must_keep[0]:must_keep[1]])
                budget = max(0, max_chars - len(tail_block) - len(marker))
                head_block = ""
                for start_i, end_i, _score in selected:
                    if (start_i, end_i, _score) == must_keep:
                        continue
                    block = "\n".join(lines[start_i:end_i])
                    candidate = (head_block + "\n" + block) if head_block else block
                    if len(candidate) <= budget:
                        head_block = candidate
                text = (head_block.rstrip() + marker + tail_block) if head_block else tail_block
            if len(text) > max_chars:
                text = text[:max_chars]
        return text

    selected: list[tuple[int, int, int]] = []
    if must_keep is not None:
        selected.append(must_keep)
    for w in merged:
        if w[0] == 0 and w not in selected:
            selected.insert(0, w)
            break
    for w in sorted(merged, key=lambda x: (-x[2], x[0])):
        if w in selected:
            continue
        trial = selected + [w]
        if len(_render(trial)) <= max_chars:
            selected = trial
    if not selected:
        selected = [must_keep] if must_keep is not None else [merged[0]]
    text = _render(selected)
    selected = sorted(selected, key=lambda x: x[0])
    included = [[s + 1, e] for s, e, _ in selected]
    return text, included, _omitted(included)


def read_files_for_context(
    repo_path: Path,
    rel_paths: list[str],
    max_files: int = 12,
    max_chars_per_file: int = 20_000,
    max_total_chars: int = 80_000,
    *,
    fully_read: set[str] | None = None,
    focus_keywords: list[str] | None = None,
    trim_report: list[dict[str, object]] | None = None,
) -> str:
    """Read requested files with line numbers, subject to count and size limits."""
    chunks: list[str] = []
    total = 0
    root = repo_path.resolve()
    seen: set[str] = set()
    keywords = [k.casefold() for k in (focus_keywords or []) if k]
    for rel in rel_paths:
        if len(chunks) >= max_files or total >= max_total_chars:
            if trim_report is not None:
                trim_report.append({"path": rel, "reason": "context_limit", "omitted_line_ranges": "all"})
            continue
        if rel in seen:
            continue
        seen.add(rel)
        remaining = max_total_chars - total - (2 if chunks else 0)
        if remaining <= 0:
            break
        try:
            target = (root / rel).resolve()
            if not target.is_relative_to(root) or not target.is_file():
                continue
        except (OSError, RuntimeError, ValueError):
            continue
        complete = False
        try:
            if _is_binary_path(target):
                body = "[Skipped: binary file]"
            else:
                raw = target.read_text(encoding="utf-8", errors="replace")
                raw_lines = raw.splitlines()
                complete = len(raw) <= max_chars_per_file
                if not complete:
                    content, included_ranges, omitted_ranges = _truncate_with_focus(raw, max_chars_per_file, keywords)
                    if trim_report is not None:
                        trim_report.append({
                            "path": rel,
                            "reason": "max_chars_per_file",
                            "total_lines": len(raw_lines),
                            "included_line_ranges": included_ranges,
                            "omitted_line_ranges": omitted_ranges,
                        })
                else:
                    content = raw
                body = "\n".join(f"{i+1:4d} | {line}" for i, line in enumerate(content.splitlines()))
        except OSError as e:
            body = f"[Read error: {e}]"
        block = f"=== {rel} ===\n{body}"
        if len(block) > remaining:
            marker = "\n... (total context truncated)"
            chunks.append(block[:remaining - len(marker)] + marker if remaining > len(marker) else block[:remaining])
            if trim_report is not None:
                trim_report.append({
                    "path": rel,
                    "reason": "max_total_chars",
                    "omitted_line_ranges": "tail",
                })
            break
        total += len(block) + (2 if chunks else 0)
        chunks.append(block)
        if fully_read is not None and complete:
            fully_read.add(rel)
    if trim_report is not None:
        reported = {str(item.get("path")) for item in trim_report}
        for rel in rel_paths:
            if rel not in seen and rel not in reported:
                trim_report.append({"path": rel, "reason": "not_read", "omitted_line_ranges": "all"})
    return "\n\n".join(chunks) if chunks else "No readable files."[:max(0, max_total_chars)]


def extract_task_keywords(prompt: str, min_len: int = 4, max_keywords: int = 8) -> list[str]:
    words = re.findall(r"[\w./-]+", prompt)
    stop = {"that", "this", "with", "from", "file", "tiedosto", "lisää", "muuta", "korjaa", "function", "class"}
    short_keywords = {"api", "cli", "db", "llm", "ocr"}
    out: list[str] = []
    seen: set[str] = set()
    for w in words:
        w = w.rstrip(".")
        wl = w.lower().strip("./-")
        if (len(wl) < min_len and wl not in short_keywords) or wl in stop or wl in seen:
            continue
        seen.add(wl)
        out.append(w)
        if len(out) >= max_keywords:
            break
    return out


def compact_repo_summary(
    repo_map: RepoMap,
    prompt: str,
    *,
    max_chars: int,
    exclude_paths: set[str] | None = None,
    trim_report: list[dict[str, object]] | None = None,
) -> str:
    """Prioritize relevant entries and omit files already included in full."""
    if max_chars == 0:
        return ""
    if not exclude_paths and len(repo_map.summary) <= max_chars:
        return repo_map.summary

    keywords = {word.casefold() for word in extract_task_keywords(prompt, max_keywords=32)}
    blocks: list[list[str]] = []
    for line in repo_map.summary.splitlines():
        if line.startswith("FILE: ") or not blocks:
            blocks.append([])
        blocks[-1].append(line)

    def matches(text: str) -> int:
        folded = text.casefold()
        parts = set(re.findall(r"[^\W_]+", folded))
        return sum(word in parts or (len(word) >= 4 and word in folded) for word in keywords)

    ranked = []
    remaining_blocks = []
    for header, *details in blocks:
        path = header.removeprefix("FILE: ").split(" (", 1)[0]
        if exclude_paths and path in exclude_paths:
            continue
        remaining_blocks.extend([header, *details])
        exact_path = path.casefold() in keywords
        path_score = matches(path)
        relevant = []
        owner = None
        for line in details:
            symbol = re.match(r"^\s+(?:(?:async )?def|class) (\w+)", line)
            if line.startswith("  class "):
                owner = line
            elif not line.startswith("    "):
                owner = None
            if symbol and matches(symbol[1]):
                if owner is not None and owner != line:
                    relevant.append(owner)
                relevant.append(line)
        ranked.append((exact_path, bool(relevant), path_score, header, details, list(dict.fromkeys(relevant))))

    filtered = "\n".join(remaining_blocks)
    if len(filtered) <= max_chars:
        return filtered

    ranked.sort(key=lambda entry: entry[:3], reverse=True)
    notice = "[Repository map truncated]"
    if max_chars < len(notice):
        return ""
    remaining = max_chars - len(notice)
    result = []
    included = set()
    for exact_path, has_symbols, score, header, _, relevant in ranked:
        if not (exact_path or has_symbols or score):
            break
        if len(header) + 1 <= remaining:
            result.append(header)
            included.add(header)
            remaining -= len(header) + 1
            for line in relevant:
                if len(line) + 1 <= remaining:
                    result.append(line)
                    remaining -= len(line) + 1

    for _, _, _, header, details, _ in ranked:
        if header in included:
            continue
        block = "\n".join([header, *details])
        if len(block) + 1 > remaining:
            block = header
        if len(block) + 1 <= remaining:
            result.append(block)
            remaining -= len(block) + 1

    rendered = "\n".join([*result, notice])
    if trim_report is not None:
        included_paths = {
            line.removeprefix("FILE: ").split(" (", 1)[0]
            for line in result
            if line.startswith("FILE: ")
        }
        for header, *_ in blocks:
            if not header.startswith("FILE: "):
                continue
            path = header.removeprefix("FILE: ").split(" (", 1)[0]
            if exclude_paths and path in exclude_paths:
                continue
            if path not in included_paths:
                trim_report.append({
                    "path": path,
                    "reason": "repo_map_budget",
                    "omitted_line_ranges": "all",
                })
    return rendered


def select_files_for_task(
    repo_path: Path,
    prompt: str,
    planner_files: list[str],
    git_repo,
    max_files: int = 12,
    *,
    atlas_path: Path | None = None,
    python_graph: PythonGraph | None = None,
    on_status: Callable[[str], None] | None = None,
) -> list[str]:
    if max_files <= 0:
        return []
    root = repo_path.resolve()
    selected: list[str] = []
    seen: set[str] = set()

    def add(rel: Path) -> None:
        path = rel.as_posix()
        if rel.is_absolute() or ".." in rel.parts or path in seen:
            return
        try:
            target = (root / rel).resolve()
        except (OSError, RuntimeError, ValueError):
            return
        if not target.is_relative_to(root) or not target.is_file():
            return
        seen.add(path)
        selected.append(path)

    for f in planner_files:
        add(Path(str(f).replace("\\", "/")))
        if len(selected) >= max_files:
            return selected[:max_files]

    keywords = extract_task_keywords(prompt)
    if python_graph and not any(path in python_graph.files for path in selected):
        seed = python_graph.seed(keywords)
        if seed:
            add(Path(seed))
    if atlas_path and any(Path(path).suffix.lower() == ".py" for path in selected):
        try:
            neighbors = find_related_files(
                atlas_path, root, git_repo, selected,
                lambda path: _should_ignore(path, DEFAULT_IGNORE_DIRS, DEFAULT_IGNORE_GLOBS),
                limit=min(3, max_files - len(selected)),
            )
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
            if on_status:
                on_status(f"Atlas analysis unavailable ({type(exc).__name__}). Continuing with keyword search.")
        else:
            first_neighbor = len(selected)
            for neighbor in neighbors:
                add(Path(neighbor))
            if on_status:
                added = selected[first_neighbor:]
                message = f"Atlas added related files {added}." if added else "Atlas found no eligible related files."
                on_status(message)
    elif python_graph:
        for neighbor, edge in python_graph.neighbors(selected, min(3, max_files - len(selected)), keywords):
            count = len(selected)
            add(Path(neighbor))
            if on_status and len(selected) > count:
                symbol = f" ({edge.symbol})" if edge.symbol else ""
                on_status(f"Python graph added {neighbor}: {edge.kind} {edge.source}:{edge.line} -> {edge.target}{symbol}.")

    grep_paths = getattr(git_repo, "grep_paths", None)
    for kw in keywords:
        if len(selected) >= max_files:
            break
        try:
            if grep_paths is not None:
                paths = grep_paths(kw)
            else:
                matches = re.finditer(r"^([^:\n]+):\d+:", git_repo.grep_symbol(kw), re.MULTILINE)
                paths = [match.group(1) for match in matches]
        except Exception:
            continue
        for path in paths:
            add(Path(path))
            if len(selected) >= max_files:
                break

    # If still empty, select a few small source files.
    if not selected:
        try:
            candidates = []
            for p in sorted(root.rglob("*")):
                if not p.is_file():
                    continue
                rel = p.relative_to(root)
                if _should_ignore(rel, DEFAULT_IGNORE_DIRS, DEFAULT_IGNORE_GLOBS):
                    continue
                if p.suffix.lower() not in {".py", ".md", ".toml", ".json", ".yaml", ".yml", ".ts", ".js"}:
                    continue
                try:
                    sz = p.stat().st_size
                except Exception:
                    continue
                if sz > 50_000:
                    continue
                candidates.append((sz, rel.as_posix()))
            for _, rel in sorted(candidates)[: min(5, max_files)]:
                add(Path(rel))
        except Exception:
            pass

    return selected[:max_files]
