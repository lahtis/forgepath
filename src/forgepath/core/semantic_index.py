from __future__ import annotations

import hashlib
import json
import math
import re
import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .code_intel import calibrate_chunk_budget, chunk_by_ast
from .context import DEFAULT_IGNORE_DIRS, DEFAULT_IGNORE_GLOBS, _is_binary_path, _should_ignore
from .utils.env import get_env

_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+")
DEFAULT_DIM = 256


def _tokenize(text: str) -> list[str]:
    return [t.lower() for t in _TOKEN_RE.findall(text or "") if t]


def _l2_normalize(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


class HashingEmbedder:
    """Deterministic local embedding backend (hashing trick, no external model)."""

    def __init__(self, dim: int = DEFAULT_DIM):
        self.dim = dim

    def embed(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        tokens = _tokenize(text)
        if not tokens:
            return vec
        for tok in tokens:
            h = hashlib.blake2b(tok.encode("utf-8"), digest_size=8).digest()
            idx = int.from_bytes(h[:4], "little") % self.dim
            sign = 1.0 if (h[4] & 1) == 0 else -1.0
            vec[idx] += sign
        # char n-grams for some robustness
        s = (text or "").lower()
        for n in (3, 4):
            for i in range(max(0, len(s) - n + 1)):
                ng = s[i : i + n]
                h = hashlib.blake2b(ng.encode("utf-8"), digest_size=8).digest()
                idx = int.from_bytes(h[:4], "little") % self.dim
                sign = 1.0 if (h[4] & 1) == 0 else -1.0
                vec[idx] += 0.15 * sign
        return _l2_normalize(vec)


@dataclass
class ChunkRecord:
    path: str
    lineno: int | None
    end_lineno: int | None
    kind: str | None
    name: str | None
    text: str
    mtime: float
    embedding: list[float]


def _cosine(a: list[float], b: list[float]) -> float:
    # vectors expected normalized
    n = min(len(a), len(b))
    return sum(a[i] * b[i] for i in range(n))


def _iter_repo_files(repo_path: Path, max_files: int = 2000) -> Iterable[Path]:
    root = repo_path.resolve()
    count = 0
    for p in sorted(root.rglob("*")):
        if count >= max_files:
            break
        rel = p.relative_to(root)
        if _should_ignore(rel, DEFAULT_IGNORE_DIRS, DEFAULT_IGNORE_GLOBS):
            continue
        try:
            if not p.is_file() or (p.is_symlink() and not p.resolve().is_relative_to(root)):
                continue
            if p.stat().st_size > 300_000:
                continue
        except (OSError, RuntimeError):
            continue
        if _is_binary_path(p):
            continue
        count += 1
        yield p


def _chunk_file(path: Path, rel: str, *, max_chunk_chars: int = 1800) -> list[dict[str, Any]]:
    try:
        source = path.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return []
    if path.suffix.lower() == ".py":
        try:
            chunks = chunk_by_ast(source, rel, max_chunk_chars=max_chunk_chars)
            if chunks:
                return chunks
        except Exception:
            pass
    # Fall back to optional tree-sitter grammars.
    try:
        from .tree_sitter_intel import chunk_with_tree_sitter

        ts_chunks = chunk_with_tree_sitter(path, source)
        if ts_chunks:
            return ts_chunks
    except Exception:
        pass
    # generic text chunking by lines/windows (budget-calibrated char cap)
    lines = source.splitlines()
    out: list[dict[str, Any]] = []
    window = 40
    step = 30
    i = 0
    while i < len(lines):
        j = min(len(lines), i + window)
        text = "\n".join(lines[i:j]).strip()
        if text:
            out.append({"text": text[:max(200, int(max_chunk_chars))], "metadata": {"file": rel, "name": None, "kind": "text", "lineno": i + 1, "end_lineno": j}})
        if j >= len(lines):
            break
        i += step
    return out[:200]


class SemanticIndex:
    def __init__(self, repo_path: Path, index_path: Path | None = None, dim: int = DEFAULT_DIM):
        self.repo_path = repo_path.resolve()
        self.index_path = index_path or (self.repo_path / ".forgepath_index.sqlite3")
        self.dim = dim
        self.embedder = HashingEmbedder(dim=dim)
        self._ensure()

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(str(self.index_path))
        con.execute("PRAGMA journal_mode=WAL;")
        return con

    def _ensure(self) -> None:
        self.index_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as con:
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS chunks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    path TEXT NOT NULL,
                    lineno INTEGER,
                    end_lineno INTEGER,
                    kind TEXT,
                    name TEXT,
                    text TEXT NOT NULL,
                    mtime REAL NOT NULL,
                    embedding TEXT NOT NULL
                )
                """
            )
            con.execute("CREATE INDEX IF NOT EXISTS idx_chunks_path ON chunks(path)")
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS files (
                    path TEXT PRIMARY KEY,
                    mtime REAL NOT NULL
                )
                """
            )

    def build(self, max_files: int = 2000, *, max_chunk_chars: int | None = None) -> dict[str, Any]:
        root = self.repo_path
        files_indexed = 0
        chunks_indexed = 0
        # Calibrate chunk budget from observed data when not explicitly provided.
        budget = int(max_chunk_chars) if max_chunk_chars else 1800
        if not max_chunk_chars:
            sample_sizes: list[int] = []
            for p in list(_iter_repo_files(root, max_files=min(max_files, 200)))[:50]:
                rel = p.relative_to(root).as_posix()
                for ch in _chunk_file(p, rel, max_chunk_chars=budget):
                    t = ch.get("text") or ""
                    if t:
                        sample_sizes.append(len(t))
                    if len(sample_sizes) >= 400:
                        break
                if len(sample_sizes) >= 400:
                    break
            budget = calibrate_chunk_budget(sample_sizes, default=budget)
        with self._connect() as con:
            # simple rebuild strategy for correctness
            con.execute("DELETE FROM chunks")
            con.execute("DELETE FROM files")
            for p in _iter_repo_files(root, max_files=max_files):
                rel = p.relative_to(root).as_posix()
                try:
                    mtime = p.stat().st_mtime
                except Exception:
                    mtime = 0.0
                file_chunks = _chunk_file(p, rel, max_chunk_chars=budget)
                if not file_chunks:
                    continue
                files_indexed += 1
                con.execute("INSERT OR REPLACE INTO files(path, mtime) VALUES (?, ?)", (rel, mtime))
                for ch in file_chunks:
                    meta = ch.get("metadata") or {}
                    text = (ch.get("text") or "")[:max(200, budget)]
                    name = meta.get("qualname") or meta.get("name") or ""
                    kind = meta.get("kind") or ""
                    sig = meta.get("signature") or ""
                    emb = self.embedder.embed(f"{name}\n{kind}\n{sig}\n{text}\n{rel}")
                    con.execute(
                        "INSERT INTO chunks(path, lineno, end_lineno, kind, name, text, mtime, embedding) VALUES (?,?,?,?,?,?,?,?)",
                        (
                            rel,
                            meta.get("lineno"),
                            meta.get("end_lineno"),
                            meta.get("kind"),
                            meta.get("name"),
                            text,
                            mtime,
                            json.dumps(emb),
                        ),
                    )
                    chunks_indexed += 1
        return {"index_path": str(self.index_path), "files_indexed": files_indexed, "chunks_indexed": chunks_indexed, "dim": self.dim, "max_chunk_chars": budget}

    def query(self, query: str, top_k: int = 10, max_candidates: int = 5000) -> list[dict[str, Any]]:
        q = (query or "").strip()
        if not q:
            return []
        q_emb = self.embedder.embed(q)
        results: list[dict[str, Any]] = []
        with self._connect() as con:
            rows = con.execute(
                "SELECT path, lineno, end_lineno, kind, name, text, embedding FROM chunks LIMIT ?",
                (max(1, int(max_candidates)),),
            ).fetchall()
        for path, lineno, end_lineno, kind, name, text, emb_json in rows:
            try:
                emb = json.loads(emb_json)
            except Exception:
                continue
            if not isinstance(emb, list):
                continue
            score = _cosine(q_emb, emb)
            if score <= 0:
                continue
            try:
                if not (self.repo_path / path).resolve().is_relative_to(self.repo_path):
                    continue
            except (OSError, RuntimeError, ValueError):
                continue
            snippet = (text or "").strip()
            if len(snippet) > 500:
                snippet = snippet[:500] + "\n... (snippet truncated)"
            results.append(
                {
                    "score": round(float(score), 6),
                    "path": path,
                    "lineno": lineno,
                    "end_lineno": end_lineno,
                    "kind": kind,
                    "name": name,
                    "snippet": snippet,
                }
            )
        results.sort(key=lambda x: (-x["score"], str(x.get("path", "")), int(x.get("lineno") or 0)))
        return results[: max(1, min(int(top_k), 50))]


def default_index_path(repo_path: Path) -> Path:
    override = get_env("FORGEPATH_INDEX_PATH", "").strip()
    if override:
        p = Path(override)
        return p if p.is_absolute() else (repo_path / p)
    return repo_path / ".forgepath_index.sqlite3"
