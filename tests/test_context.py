import json
import subprocess
from pathlib import Path

from coding_agent.core import atlas
from coding_agent.core.context import (
    build_repo_map,
    extract_task_keywords,
    read_files_for_context,
    select_files_for_task,
)
from coding_agent.core.git_ops import GitRepo


def test_build_repo_map_python_ast_and_other_files(tmp_path: Path):
    (tmp_path / "app.py").write_text(
        "class A:\n    def m(self, x):\n        return x\n\ndef f(y):\n    return y\n",
        encoding="utf-8",
    )
    (tmp_path / "notes.txt").write_text("hello notes\nsecond\n", encoding="utf-8")
    (tmp_path / "big.bin").write_bytes(b"\x00\x01\x02\x03")

    repo_map = build_repo_map(tmp_path, max_file_bytes=200_000)
    assert repo_map.file_count >= 2
    assert repo_map.python_file_count == 1
    assert "FILE: app.py" in repo_map.summary
    assert "class A" in repo_map.summary
    assert "def f(y)" in repo_map.summary
    assert "FILE: notes.txt" in repo_map.summary
    assert "skipped: binary" in repo_map.summary or "big.bin" in repo_map.summary


def test_build_repo_map_respects_ignore_and_size(tmp_path: Path):
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "x.js").write_text("console.log('x')\n", encoding="utf-8")
    (tmp_path / "large.txt").write_text("a" * 5000, encoding="utf-8")
    repo_map = build_repo_map(tmp_path, max_file_bytes=100)
    assert "node_modules/x.js" not in repo_map.summary
    assert "skipped: too large" in repo_map.summary


def test_read_files_for_context_safety_and_limits(tmp_path: Path):
    (tmp_path / "a.txt").write_text("line1\nline2\n", encoding="utf-8")
    outside = tmp_path.parent / "outside.txt"
    outside.write_text("secret", encoding="utf-8")
    try:
        out = read_files_for_context(tmp_path, ["a.txt", "../outside.txt", "missing.txt"], max_files=5)
        assert "=== a.txt ===" in out
        assert "1 | line1" in out
        assert "secret" not in out
        assert "outside.txt" not in out
    finally:
        if outside.exists():
            outside.unlink()


def test_read_files_for_context_truncation(tmp_path: Path):
    (tmp_path / "b.txt").write_text("x" * 500, encoding="utf-8")
    out = read_files_for_context(tmp_path, ["b.txt"], max_chars_per_file=50, max_total_chars=200)
    assert "lyhennetty" in out or "rajattu" in out


def test_extract_task_keywords():
    kws = extract_task_keywords("Lisää funktio parse_config tiedostoon core/config.py", min_len=4)
    joined = " ".join(kws).lower()
    assert "parse_config" in joined or "config" in joined


def test_select_files_for_task_uses_planner_and_grep(tmp_path: Path, monkeypatch):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.py").write_text("def target():\n    pass\n", encoding="utf-8")
    (tmp_path / "src" / "b.py").write_text("x=1\n", encoding="utf-8")

    class FakeGit:
        def grep_symbol(self, symbol):
            if "target" in symbol.lower():
                return "src/a.py:1:def target():"
            return ""

    selected = select_files_for_task(tmp_path, "muuta target funktiota", ["src/b.py"], FakeGit(), max_files=10)
    assert "src/b.py" in selected
    assert "src/a.py" in selected


def test_read_files_for_context_blocks_sibling_prefix_escape(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "a.txt").write_text("ok\n", encoding="utf-8")
    sibling = tmp_path / "repo-sibling"
    sibling.mkdir()
    secret = sibling / "secret.txt"
    secret.write_text("TOPSECRET\n", encoding="utf-8")

    # Path resolves to sibling dir whose name starts with repo name (classic startswith bug).
    out = read_files_for_context(repo, ["a.txt", "../repo-sibling/secret.txt"])
    assert "ok" in out
    assert "TOPSECRET" not in out
    assert "secret.txt" not in out


def test_read_files_for_context_blocks_dotdot_and_symlink_escape(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "a.txt").write_text("ok\n", encoding="utf-8")
    outside = tmp_path / "outside.txt"
    outside.write_text("TOPSECRET\n", encoding="utf-8")

    # .. traversal
    out = read_files_for_context(repo, ["../outside.txt", "a.txt"])
    assert "TOPSECRET" not in out
    assert "ok" in out

    # symlink inside repo pointing outside
    link = repo / "leak.txt"
    try:
        link.symlink_to(outside)
    except (OSError, NotImplementedError):
        return  # symlinks not supported in this environment
    out2 = read_files_for_context(repo, ["leak.txt", "a.txt"])
    assert "TOPSECRET" not in out2
    assert "ok" in out2


def test_select_files_for_task_blocks_sibling_prefix_escape(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "a.py").write_text("def target():\n    return 1\n", encoding="utf-8")
    sibling = tmp_path / "repo-sibling"
    sibling.mkdir()
    (sibling / "secret.py").write_text("SECRET = 1\n", encoding="utf-8")

    class FakeGit:
        def grep_symbol(self, symbol):
            return ""

    selected = select_files_for_task(repo, "target", ["a.py", "../repo-sibling/secret.py"], FakeGit(), max_files=10)
    assert "a.py" in selected
    assert not any("secret" in s for s in selected)
    assert not any("repo-sibling" in s for s in selected)


def test_atlas_selects_related_files_from_a_tracked_snapshot(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    tracked = [
        "app.py", "caller.py", "worker.py", "helper.py", "test_a.py", "test_app.py",
        "candidate.py", "settings.json", ".hidden.py",
    ]
    for name in [*tracked, "untracked.py"]:
        (repo / name).write_text("", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "--", *tracked], check=True)
    script = tmp_path / "atlas.py"
    script.touch()
    monkeypatch.setenv("ATLAS_TEST_SECRET", "secret")
    run = subprocess.run

    def run_atlas(command, **kwargs):
        if command[0] == "git":
            return run(command, **kwargs)
        snapshot = Path(command[-3])
        assert {path.name for path in snapshot.iterdir()} == {
            "app.py", "caller.py", "worker.py", "helper.py", "test_a.py", "test_app.py", "candidate.py",
        }
        assert "ATLAS_TEST_SECRET" not in kwargs["env"]
        output = Path(command[-1])
        output.mkdir()
        edges = [
            {"source": name, "target": "app.py", "type": relation, "confidence_v3": confidence}
            for name, relation, confidence in [
                ("caller.py", "symbol_calls", "resolved_static"),
                ("worker.py", "symbol_calls", "resolved_static"),
                ("helper.py", "symbol_calls", "resolved_static"),
                ("test_a.py", "symbol_calls", "resolved_static"),
                ("test_app.py", "import", "resolved_static"),
                ("untracked.py", "symbol_calls", "resolved_static"),
                ("../outside.py", "symbol_calls", "resolved_static"),
                ("candidate.py", "symbol_calls", "candidate"),
            ]
        ]
        (output / "GRAPH_INTEGRITY.json").write_text('{"valid":true}', encoding="utf-8")
        (output / "graph-index.json").write_text(
            json.dumps({"schema_version": 3, "edges": edges}), encoding="utf-8",
        )

    monkeypatch.setattr(atlas.subprocess, "run", run_atlas)
    git = GitRepo(repo)
    statuses = []
    result = select_files_for_task(repo, "", ["app.py"], git, max_files=4,
                                   atlas_path=script, on_status=statuses.append)

    assert result == ["app.py", "caller.py", "helper.py", "test_app.py"]
    assert "test_app.py" in statuses[0]


def test_atlas_failure_preserves_keyword_selection(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "app.py").touch()
    (repo / "related.py").touch()
    git = GitRepo(repo)
    monkeypatch.setattr(git, "grep_symbol", lambda keyword: "related.py:1:def target():")
    statuses = []
    result = select_files_for_task(repo, "target", ["app.py"], git,
                                   atlas_path=repo / "atlas.py", on_status=statuses.append)

    assert result == ["app.py", "related.py"]
    assert "Continuing with keyword search" in statuses[0]
