from __future__ import annotations

from pathlib import Path

from forgepath.core.config import NotesRecallConfig
from forgepath.core.notes_recall import RecallHit, format_recall_evidence, recall_notes


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_recall_disabled_returns_empty(tmp_path: Path) -> None:
    _write(tmp_path / "AGENTS.md", "GTK4 paths are canonical.")
    cfg = NotesRecallConfig(enabled=False)
    assert recall_notes("GTK4 paths", tmp_path, cfg) == []


def test_recall_finds_relevant_note(tmp_path: Path) -> None:
    _write(tmp_path / "AGENTS.md", "Use canonical GTK4 paths only. No legacy fallback.")
    _write(tmp_path / "docs" / "other.md", "Cooking recipes and gardening.")
    cfg = NotesRecallConfig(enabled=True, sources=["AGENTS.md", "docs"], max_files=3, max_snippets=3)
    hits = recall_notes("How should GTK4 paths work?", tmp_path, cfg)
    assert hits
    assert hits[0].path == "AGENTS.md"
    assert "gtk4" in " ".join(hits[0].matched_terms).lower()


def test_recall_excludes_directories(tmp_path: Path) -> None:
    _write(tmp_path / "docs" / "keep.md", "Canonical GTK4 settings path.")
    _write(tmp_path / ".venv" / "lib" / "skip.md", "Canonical GTK4 settings path.")
    cfg = NotesRecallConfig(enabled=True, sources=["docs", ".venv"], exclude=[".venv"], max_files=5)
    hits = recall_notes("GTK4 settings", tmp_path, cfg)
    paths = [h.path for h in hits]
    assert "docs/keep.md" in paths
    assert not any(".venv" in p for p in paths)


def test_recall_respects_limit_and_is_deterministic(tmp_path: Path) -> None:
    _write(tmp_path / "docs" / "a.md", "Planner recall should find AGENTS decisions.")
    _write(tmp_path / "docs" / "b.md", "Planner recall should find BACKLOG decisions.")
    _write(tmp_path / "docs" / "c.md", "Planner recall should find changelog decisions.")
    cfg = NotesRecallConfig(enabled=True, sources=["docs"], max_files=2, max_snippets=2)
    hits1 = recall_notes("planner recall decisions", tmp_path, cfg)
    hits2 = recall_notes("planner recall decisions", tmp_path, cfg)
    assert [h.to_dict() for h in hits1] == [h.to_dict() for h in hits2]
    assert len(hits1) <= 2


def test_format_recall_evidence() -> None:
    text = format_recall_evidence([
        RecallHit(path="AGENTS.md", line=1, snippet="No legacy fallback.", matched_terms=["legacy"], score=1.0)
    ])
    assert "evidence only" in text.lower()
    assert "AGENTS.md:1" in text
    assert "legacy" in text


def test_engine_build_repo_evidence_includes_notes_recall(tmp_path: Path) -> None:
    from forgepath.core.config import AgentConfig
    from forgepath.core.engine import ForgepathEngine

    _write(tmp_path / "AGENTS.md", "Use canonical GTK4 paths only. No legacy fallback.")
    cfg = AgentConfig()
    cfg.notes_recall.enabled = True
    cfg.notes_recall.inject_into_planner = True
    cfg.notes_recall.sources = ["AGENTS.md"]

    engine = ForgepathEngine(tmp_path, router=None, config=cfg)
    evidence = engine._build_repo_evidence("How should GTK4 paths work?", ["AGENTS.md"])
    assert "Project notes recall" in evidence
    assert "AGENTS.md" in evidence
