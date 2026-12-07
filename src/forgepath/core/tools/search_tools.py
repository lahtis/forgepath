from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Any

from ..code_intel import chunk_by_ast
from ..context import DEFAULT_IGNORE_DIRS, DEFAULT_IGNORE_GLOBS, _is_binary_path, _should_ignore
from ..semantic_index import SemanticIndex, default_index_path

_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+")


def _tokens(text: str) -> list[str]:
    return [t.lower() for t in _TOKEN_RE.findall(text or "") if len(t) >= 2]


def _score(query_tokens: list[str], text: str, metadata: dict[str, Any] | None = None) -> float:
    if not query_tokens:
        return 0.0
    hay = (text or "").lower()
    meta_text = " ".join(str(v) for v in (metadata or {}).values()).lower()
    score = 0.0
    for qt in query_tokens:
        if qt in meta_text:
            score += 3.0
        # count occurrences with diminishing weight
        c = hay.count(qt)
        if c:
            score += 1.0 + min(c, 5) * 0.2
        # partial stem-ish prefix match
        if len(qt) >= 4 and re.search(rf"\b{re.escape(qt[:4])}", hay):
            score += 0.2
    # prefer smaller focused chunks slightly
    length_penalty = 1.0 / (1.0 + math.log10(max(len(hay), 10)))
    return score * (0.7 + 0.3 * length_penalty)


def _lexical_search_repo(repo_path: Path, query: str, top_k: int = 10, max_files: int = 400) -> dict[str, Any]:
    q = (query or "").strip()
    q_tokens = _tokens(q)
    if not q_tokens:
        return {"query": q, "results": [], "note": "empty query"}
    root = repo_path.resolve()
    results: list[dict[str, Any]] = []
    files_scanned = 0

    candidates: list[Path] = []
    for p in sorted(root.rglob("*")):
        if len(candidates) >= max_files:
            break
        if not p.is_file():
            continue
        try:
            if not p.resolve().is_relative_to(root):
                continue
            rel = p.relative_to(root)
        except Exception:
            continue
        if _should_ignore(rel, set(DEFAULT_IGNORE_DIRS), set(DEFAULT_IGNORE_GLOBS)):
            continue
        try:
            if p.stat().st_size > 200_000:
                continue
        except Exception:
            continue
        if _is_binary_path(p):
            continue
        candidates.append(p)

    for p in candidates:
        files_scanned += 1
        rel = p.relative_to(root).as_posix()
        try:
            source = p.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        if p.suffix.lower() == ".py":
            try:
                chunks = chunk_by_ast(source, rel)
            except Exception:
                chunks = []
            for ch in chunks:
                meta = dict(ch.get("metadata") or {})
                meta["file"] = rel
                text = ch.get("text") or ""
                s = _score(q_tokens, text, meta)
                if s <= 0:
                    continue
                snippet = text.strip()
                if len(snippet) > 500:
                    snippet = snippet[:500] + "\n... (snippet truncated)"
                results.append({
                    "score": round(s, 4),
                    "path": rel,
                    "lineno": meta.get("lineno"),
                    "end_lineno": meta.get("end_lineno"),
                    "kind": meta.get("kind"),
                    "name": meta.get("name"),
                    "qualname": meta.get("qualname"),
                    "snippet": snippet,
                })
        else:
            lines = source.splitlines()
            for i, line in enumerate(lines, start=1):
                if not line.strip():
                    continue
                s = _score(q_tokens, line, {"file": rel, "lineno": i})
                if s < 1.5:
                    continue
                start = max(1, i - 1)
                end = min(len(lines), i + 1)
                snippet = "\n".join(f"{ln}: {lines[ln-1]}" for ln in range(start, end + 1))
                results.append({"score": round(s, 4), "path": rel, "lineno": start, "end_lineno": end, "kind": "text", "name": None, "snippet": snippet[:500]})
                if len(results) > top_k * 20:
                    break

    results.sort(key=lambda x: (-float(x.get("score", 0)), str(x.get("path", "")), int(x.get("lineno") or 0)))
    top = results[: max(1, min(int(top_k), 30))]
    return {
        "query": q,
        "top_k": len(top),
        "files_scanned": files_scanned,
        "freshness": "local-repo",
        "source_priority": "primary (repository code/content)",
        "backend": "lexical-ast-fallback",
        "results": top,
        "note": "Lexical/AST-chunk fallback search. Use read_file/grep/git history for deeper verification.",
    }


def build_semantic_index(repo_path: Path, max_files: int = 2000) -> dict[str, Any]:
    idx = SemanticIndex(repo_path.resolve(), index_path=default_index_path(repo_path.resolve()))
    stats = idx.build(max_files=max_files)
    stats["backend"] = "vector-index-hashing"
    return stats


def semantic_search_repo(repo_path: Path, query: str, top_k: int = 10, max_files: int = 400, mode: str = "auto") -> dict[str, Any]:
    """Semantic search over repository chunks.
    mode: auto|vector|lexical. auto uses vector index if present, else lexical fallback.
    Vector backend: SQLite index with local hashing embeddings (deterministic, offline).
    """
    q = (query or "").strip()
    root = repo_path.resolve()
    if not q:
        return {"query": q, "results": [], "note": "empty query"}

    if mode in {"auto", "vector"}:
        idx_path = default_index_path(root)
        if idx_path.exists():
            try:
                idx = SemanticIndex(root, index_path=idx_path)
                # Lazy incremental refresh: cheap when unchanged (mtime checks).
                refresh = None
                try:
                    refresh = idx.build(max_files=max(2000, int(max_files or 0)))
                except Exception:
                    refresh = None
                results = idx.query(q, top_k=top_k)
                out = {
                    "query": q,
                    "top_k": len(results),
                    "files_scanned": None,
                    "freshness": "local-repo",
                    "source_priority": "primary (repository code/content)",
                    "backend": "vector-index-hashing",
                    "index_path": str(idx_path),
                    "results": results,
                    "note": "Vector semantic search (local hashing embeddings, SQLite index). Index is incrementally refreshed before query; verify with read_file/grep.",
                }
                if isinstance(refresh, dict):
                    out["index_refresh"] = {
                        "files_indexed": refresh.get("files_indexed"),
                        "files_skipped_unchanged": refresh.get("files_skipped_unchanged"),
                        "files_removed": refresh.get("files_removed"),
                        "incremental": refresh.get("incremental"),
                    }
                return out
            except Exception as e:
                if mode == "vector":
                    return {"query": q, "results": [], "error": f"vector search failed: {e}"}
        elif mode == "vector":
            return {"query": q, "results": [], "error": "vector index not found; run semantic_index_build first"}

    return _lexical_search_repo(root, q, top_k=top_k, max_files=max_files)
