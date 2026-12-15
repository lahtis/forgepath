"""Read-only notes recall for planner/designer hints.

This is a lightweight, local, deterministic cue-based retriever inspired by
Barycenter's "recall" idea: rare words/names in a query point to relevant
project notes. It returns evidence hints, not instructions.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .config import NotesRecallConfig

WORD = re.compile(r"[^\W_][\w\-]*", re.UNICODE)
TOKEN = re.compile(r"[^\W_]+", re.UNICODE)
DEFAULT_EXTENSIONS = {".md", ".txt", ".rst", ".toml"}
MAX_FILE_BYTES = 512_000

STOPWORDS = set(
    """
    a about after all also an and any are as at be because been before but by can could did do does for from
    get got had has have he her here him his how i if in into is it its just like make many may me more most
    my no not now of on one only or other our out over please said same see she should so some than that the
    their them then there these they this those to up very was we were what when where which who why will with
    would yes you your
    ja tai mutta että kun jos niin myös vielä sitten nyt tämä tuo se ne he me te minä sinä hän olen olet on
    olemme ovat oli olisi voisi voimme voisin kiitos kanssa ensin kohta siellä täällä ehkä vaan vain kaikki
    jotain mitään joka mikä ihan aika tosi oikein todella tuntuu pian vähän miten miksi missä mistä mihin
    """.split()
)


@dataclass(frozen=True)
class RecallHit:
    path: str
    line: int
    snippet: str
    matched_terms: list[str]
    score: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "line": self.line,
            "snippet": self.snippet,
            "matched_terms": list(self.matched_terms),
            "score": float(self.score),
        }


def _is_probably_text_file(path: Path) -> bool:
    if path.suffix.lower() in DEFAULT_EXTENSIONS:
        return True
    # Allow extensionless known files like AGENTS or Makefile-like notes only when explicitly named.
    return path.name in {"AGENTS", "AGENTS.md", "BACKLOG.md", "CHANGELOG.md", "README.md"}


def _iter_source_files(repo_root: Path, cfg: NotesRecallConfig, *, repo_only: bool = False) -> list[Path]:
    roots: list[Path] = []
    for raw in [*cfg.sources, *cfg.extra_paths]:
        raw = str(raw or "").strip()
        if not raw:
            continue
        p = Path(raw)
        cand = p if p.is_absolute() else (repo_root / p)
        roots.append(cand)

    exclude = set(cfg.exclude)
    seen: set[str] = set()
    files: list[Path] = []

    def add_file(path: Path) -> None:
        try:
            rp = path.resolve()
        except OSError:
            rp = path
        if repo_only and not rp.is_relative_to(repo_root.resolve()):
            return
        key = str(rp)
        if key in seen or not path.is_file():
            return
        try:
            if path.stat().st_size > MAX_FILE_BYTES:
                return
        except OSError:
            return
        if not _is_probably_text_file(path):
            # also allow files explicitly named in sources
            rel_name = path.name
            explicit = {Path(s).name for s in cfg.sources} | {Path(s).name for s in cfg.extra_paths}
            if rel_name not in explicit:
                return
        seen.add(key)
        files.append(path)

    def _is_excluded(path: Path) -> bool:
        return any(part in exclude for part in path.parts)

    for root in roots:
        if not root.exists() or _is_excluded(root):
            continue
        if root.is_file():
            add_file(root)
            continue
        for dirpath, dirnames, filenames in os.walk(root):
            dir_path = Path(dirpath)
            if _is_excluded(dir_path):
                dirnames[:] = []
                continue
            dirnames[:] = sorted(d for d in dirnames if d not in exclude and not d.startswith(".git"))
            for name in sorted(filenames):
                if name in exclude:
                    continue
                path = dir_path / name
                if _is_excluded(path):
                    continue
                # skip hidden junk files except explicit ones
                if name.startswith(".") and name not in {".env.example"}:
                    continue
                add_file(path)
    return files


def _hints(text: str, stopwords: set[str] | None = None) -> dict[str, dict[str, Any]]:
    """Return cue prefixes -> {is_name, word}."""
    stop = STOPWORDS if stopwords is None else stopwords
    found: dict[str, dict[str, Any]] = {}
    for match in WORD.finditer(text or ""):
        before = (text or "")[: match.start()].rstrip()
        sentence_start = not before or before[-1] in '.!?:"\'(>'
        for i, part in enumerate(match.group().split("-")):
            low = part.lower()
            if not part or low in stop or low.isdigit():
                continue
            if part.isupper() and len(part) >= 3:
                key, name = low, True
            elif part[0].isupper() and len(part) >= 4 and not (sentence_start and i == 0):
                key, name = low[: max(4, len(low) - 2)], True
            elif len(part) >= 6:
                key, name = low[: max(5, int(len(low) * 0.7))], False
            else:
                continue
            prev = found.get(key)
            if prev is None or (name and not prev["is_name"]):
                found[key] = {"is_name": bool(name), "word": low}
            else:
                prev.setdefault("word", low)
    return found


def _display_path(path: Path, repo_root: Path) -> str:
    try:
        return str(path.resolve().relative_to(repo_root.resolve()))
    except Exception:
        return str(path)


def recall_notes(query: str, repo_root: str | Path, cfg: NotesRecallConfig | None = None, *, repo_only: bool = False) -> list[RecallHit]:
    """Return top note hits for query. Read-only and deterministic."""
    cfg = cfg or NotesRecallConfig()
    if not cfg.enabled:
        return []
    root = Path(repo_root)
    cues = _hints(query)
    if not cues:
        return []

    files = _iter_source_files(root, cfg, repo_only=repo_only)
    if not files:
        return []

    # Document frequency by cue prefix.
    doc_freq: dict[str, int] = {k: 0 for k in cues}
    file_tokens: list[tuple[Path, set[str], list[str]]] = []
    for path in files:
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        words = set(TOKEN.findall(text.lower()))
        lines = text.splitlines()
        file_tokens.append((path, words, lines))
        for cue in cues:
            if any(w.startswith(cue) for w in words):
                doc_freq[cue] += 1

    n_docs = max(1, len(file_tokens))
    hits: list[RecallHit] = []
    for path, words, lines in file_tokens:
        matched: list[str] = []
        score = 0.0
        for cue, meta in cues.items():
            if not any(w.startswith(cue) for w in words):
                continue
            matched.append(str(meta["word"]))
            df = max(1, doc_freq.get(cue, 1))
            idf = 1.0 + (1.0 / df)  # rare in selected set => slightly higher
            score += idf * (1.2 if meta["is_name"] else 1.0)
        if not matched:
            continue
        # Require at least one strong-ish match.
        if len(matched) == 1 and not any(cues[k]["is_name"] for k in cues if cues[k]["word"] in matched or any(m.startswith(k) for m in matched)):
            # allow single match only when it's rare
            only = matched[0]
            cue_key = next((k for k, v in cues.items() if v["word"] == only), None)
            if cue_key is None or doc_freq.get(cue_key, n_docs) > max(1, n_docs // 2):
                continue
        # pick best snippet line
        best_line_no = 1
        best_line = ""
        best_line_score = -1
        for i, line in enumerate(lines, start=1):
            low = line.lower()
            ls = 0
            for term in matched:
                if term.lower() in low:
                    ls += 2
            if ls > best_line_score:
                best_line_score = ls
                best_line_no = i
                best_line = line.strip()
        if not best_line:
            best_line = (lines[0].strip() if lines else "")
            best_line_no = 1 if lines else 0
        snippet = best_line[:240]
        hits.append(RecallHit(
            path=_display_path(path, root),
            line=best_line_no,
            snippet=snippet,
            matched_terms=sorted(set(matched)),
            score=round(score, 4),
        ))

    hits.sort(key=lambda h: (-h.score, h.path, h.line))
    max_files = max(0, int(cfg.max_files))
    max_snippets = max(0, int(cfg.max_snippets))
    limit = min(max_files, max_snippets) if max_files and max_snippets else (max_files or max_snippets)
    if limit <= 0:
        limit = 3
    return hits[:limit]


def format_recall_evidence(hits: list[RecallHit]) -> str:
    """Format recall hits as non-instructional evidence text."""
    if not hits:
        return ""
    lines = [
        "Notes recall hints (evidence only; verify before using):",
    ]
    for hit in hits:
        terms = ", ".join(hit.matched_terms)
        snippet = hit.snippet.replace("\n", " ").strip()
        lines.append(f"- {hit.path}:{hit.line} ({terms}): {snippet}")
    return "\n".join(lines)


__all__ = ["RecallHit", "recall_notes", "format_recall_evidence"]
