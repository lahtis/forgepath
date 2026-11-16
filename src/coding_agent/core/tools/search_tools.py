from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Any

from ..code_intel import chunk_by_ast
from ..context import DEFAULT_IGNORE_DIRS, DEFAULT_IGNORE_GLOBS, _is_binary_path, _should_ignore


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


def semantic_search_repo(repo_path: Path, query: str, top_k: int = 10, max_files: int = 400) -> dict[str, Any]:
    """Lightweight local semantic-ish search over Python AST chunks (and small text fallback).
    Returns ranked chunks with path/line metadata. No embeddings; deterministic keyword scoring.
    """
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
        if p.suffix == ".py":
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
                results.append({"score": round(s, 4), "path": rel, "lineno": meta.get("lineno"), "end_lineno": meta.get("end_lineno"), "kind": meta.get("kind"), "name": meta.get("name"), "snippet": snippet})
        else:
            # lightweight line-window fallback for non-python text files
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
        "results": top,
        "note": "Deterministic lexical/AST-chunk search (no embeddings). Use read_file/grep/git history for deeper verification.",
    }
