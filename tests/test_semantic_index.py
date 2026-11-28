from pathlib import Path

from coding_agent.core.semantic_index import SemanticIndex
from coding_agent.core.tools.builtin import create_builtin_tools
from coding_agent.core.tools.search_tools import build_semantic_index, semantic_search_repo


def test_semantic_index_build_and_vector_query(tmp_path: Path):
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "mod.py").write_text(
        "def load_configuration(path):\n    '''Read config'''\n    return {}\n\nclass ServiceRunner:\n    def start(self):\n        return load_configuration('x')\n",
        encoding="utf-8",
    )
    (tmp_path / "notes.txt").write_text("service startup instructions\n", encoding="utf-8")

    idx = SemanticIndex(tmp_path, index_path=tmp_path / ".coding_agent_index.sqlite3")
    stats = idx.build()
    assert stats["files_indexed"] >= 1
    assert stats["chunks_indexed"] >= 1

    results = idx.query("configuration loader service", top_k=5)
    assert results
    assert any(r.get("name") in {"load_configuration", "ServiceRunner"} or r.get("path") == "pkg/mod.py" for r in results)
    assert all("score" in r and "path" in r for r in results)


def test_semantic_search_uses_vector_index_when_available(tmp_path: Path):
    (tmp_path / "a.PY").write_text("def parse_config(path):\n    return path\n", encoding="utf-8-sig")
    build_semantic_index(tmp_path)
    out = semantic_search_repo(tmp_path, "parse config", top_k=5, mode="auto")
    assert out.get("backend") == "vector-index-hashing"
    assert out.get("results")
    assert any(row["name"] == "parse_config" and row["lineno"] == 1 for row in out["results"])


def test_semantic_index_skips_links_outside_repository(tmp_path: Path):
    root = tmp_path / "repo"
    root.mkdir()
    external = tmp_path / "external.py"
    external.write_text("def external_marker():\n    pass\n", encoding="utf-8")
    (root / "external.py").symlink_to(external)
    local = root / "local.py"
    local.write_text("def local_marker():\n    pass\n", encoding="utf-8")
    index = SemanticIndex(root)
    assert index.build()["files_indexed"] == 1
    assert [row["path"] for row in index.query("local_marker")] == ["local.py"]
    local.unlink()
    local.symlink_to(external)
    assert index.query("local_marker") == []


def test_semantic_search_vector_mode_without_index_returns_error(tmp_path: Path):
    out = semantic_search_repo(tmp_path, "anything", top_k=3, mode="vector")
    assert "error" in out


def test_builtin_registers_index_and_lsp_tools(tmp_path: Path):
    reg = create_builtin_tools(tmp_path)
    names = {t.name for t in reg.list()}
    assert {
        "semantic_search",
        "semantic_index_build",
        "lsp_workspace_symbols",
        "lsp_diagnostics",
        "lsp_code_actions",
        "lsp_rename",
        "lsp_apply_workspace_edit",
    }.issubset(names)
