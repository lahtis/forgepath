from __future__ import annotations

from pathlib import Path

from forgepath.core.code_intel import analyze_file_symbols
from forgepath.core.context import build_repo_map


def test_build_repo_map_uses_tree_sitter_symbols_for_rust(monkeypatch, tmp_path: Path):
    monkeypatch.setenv('XDG_CACHE_HOME', str(tmp_path / 'cache'))

    def fake_chunks(path, source):
        return [{"text": "fn hello() {}", "metadata": {"name": "hello", "kind": "function_item", "lineno": 1, "end_lineno": 1}}]

    monkeypatch.setattr('forgepath.core.tree_sitter_intel.chunk_with_tree_sitter', fake_chunks)
    repo = tmp_path / 'repo'
    repo.mkdir()
    (repo / 'main.rs').write_text('fn hello() { }\n', encoding='utf-8')

    m = build_repo_map(repo)
    assert 'FILE: main.rs' in m.summary
    assert 'function_item hello' in m.summary


def test_analyze_file_symbols_uses_tree_sitter_for_non_python(monkeypatch, tmp_path: Path):
    monkeypatch.setenv('XDG_CACHE_HOME', str(tmp_path / 'cache'))

    def fake_chunks(path, source):
        return [{"text": "fn hi() {}", "metadata": {"name": "hi", "kind": "function_item", "lineno": 2, "end_lineno": 3}}]

    monkeypatch.setattr('forgepath.core.tree_sitter_intel.chunk_with_tree_sitter', fake_chunks)
    p = tmp_path / 'lib.rs'
    p.write_text('fn hi() {}\n', encoding='utf-8')
    symbols, err = analyze_file_symbols(p)
    assert err is None
    assert [s.name for s in symbols] == ['hi']
    assert symbols[0].kind == 'function_item'
