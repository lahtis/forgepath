from pathlib import Path

from coding_agent.core.tools.builtin import create_builtin_tools
from coding_agent.core.tools.search_tools import semantic_search_repo


def test_semantic_search_repo_finds_relevant_python_symbol(tmp_path: Path):
    (tmp_path / "a.py").write_text(
        "def parse_config(path):\n    return {}\n\nclass ConfigLoader:\n    def load(self):\n        return parse_config('x')\n",
        encoding="utf-8",
    )
    (tmp_path / "b.txt").write_text("unrelated text\n", encoding="utf-8")
    out = semantic_search_repo(tmp_path, "parse_config loader", top_k=5, mode="lexical")
    assert out["results"]
    assert any(r.get("name") in {"parse_config", "ConfigLoader"} for r in out["results"])
    assert out.get("source_priority") == "primary (repository code/content)"
    assert out.get("backend") == "lexical-ast-fallback"


def test_builtin_tools_include_local_search_and_git_history_tools(tmp_path: Path):
    reg = create_builtin_tools(tmp_path)
    names = {t.name for t in reg.list()}
    assert {"semantic_search", "git_log", "git_blame", "grep", "read_file"}.issubset(names)
