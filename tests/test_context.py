import ast
import json
import os
import subprocess
from pathlib import Path

from forgepath.core import atlas
from forgepath.core.code_intel import PythonAstCache, analyze_file_symbols
from forgepath.core.context import (
    build_repo_map,
    extract_task_keywords,
    read_files_for_context,
    select_files_for_task,
)
from forgepath.core.git_ops import GitRepo


def test_read_files_reports_only_source_that_fits_in_full(tmp_path: Path):
    (tmp_path / "short.py").write_text("value = 1\n")
    (tmp_path / "long.py").write_text("value = 1\n" * 100)
    fully_read: set[str] = set()

    context = read_files_for_context(
        tmp_path, ["short.py", "long.py"], max_chars_per_file=100, fully_read=fully_read,
    )

    assert "=== long.py ===" in context
    assert fully_read == {"short.py"}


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


def test_repo_map_parses_python_with_bom_and_uppercase_suffix(tmp_path):
    (tmp_path / "MODULE.PY").write_text("def f():\n    pass\n", encoding="utf-8-sig")

    result = build_repo_map(tmp_path, ast_cache=PythonAstCache())
    assert result.python_file_count == 1
    assert "FILE: MODULE.PY\n  def f()" in result.summary


def test_repo_map_and_symbols_share_current_python_tree(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "xdg-cache"))
    path = tmp_path / "app.py"
    path.write_text("def first():\n    pass\n", encoding="utf-8")
    original_stat = path.stat()
    real_parse = ast.parse
    parsed_paths = []

    def count_parse(source, filename="<unknown>", mode="exec", **kwargs):
        parsed_paths.append(filename)
        return real_parse(source, filename, mode, **kwargs)

    monkeypatch.setattr(ast, "parse", count_parse)
    cache = PythonAstCache()
    assert "def first()" in build_repo_map(tmp_path, ast_cache=cache).summary
    symbols, error = analyze_file_symbols(path, ast_cache=cache)
    assert error is None
    assert [symbol.name for symbol in symbols] == ["first"]
    assert parsed_paths == [str(path)]

    path.write_text("def other():\n    pass\n", encoding="utf-8")
    os.utime(path, ns=(original_stat.st_atime_ns, original_stat.st_mtime_ns))
    assert path.stat().st_size == original_stat.st_size
    symbols, error = analyze_file_symbols(path, ast_cache=cache)
    assert error is None
    assert [symbol.name for symbol in symbols] == ["other"]
    assert parsed_paths == [str(path), str(path)]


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
    assert "file truncated" in out


def test_context_limit_counts_binary_blocks_and_separators(tmp_path):
    for i in range(3):
        (tmp_path / f"bin{i}").write_bytes(b"\x00")
    out = read_files_for_context(tmp_path, ["malformed\x00path", "bin0", "bin1", "bin2"], max_total_chars=56)
    assert len(out) == 56
    assert "[Skipped: binary file]" in out
    assert "bin2" not in out


def test_repo_map_ignores_links_outside_the_repo(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    external = tmp_path / "external.py"
    external.write_text("def external_symbol():\n    pass\n", encoding="utf-8")
    (root / "external.py").symlink_to(external)
    (root / "local.py").write_text("def local_symbol():\n    pass\n", encoding="utf-8")
    (root / "alias.py").symlink_to("local.py")

    result = build_repo_map(root)
    assert "external_symbol" not in result.summary
    assert "FILE: alias.py" in result.summary


def test_extract_task_keywords():
    kws = extract_task_keywords("Lisää funktio parse_config tiedostoon core/config.py", min_len=4)
    joined = " ".join(kws).lower()
    assert "parse_config" in joined or "config" in joined


def test_extract_task_keywords_keeps_short_acronyms_and_dot_paths():
    prompt = "Lisää api, db, llm ja cli. Korjaa .github/workflows/ci.yml."

    assert extract_task_keywords(prompt) == ["api", "db", "llm", "cli", ".github/workflows/ci.yml"]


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


def test_select_files_for_task_preserves_dot_paths_and_rejects_parent_paths(tmp_path):
    for name in (".github/workflows/ci.yml", "github/workflows/ci.yml", "src/app.py", "decoy.py"):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()

    selected = select_files_for_task(
        tmp_path, "", [".github/workflows/ci.yml", "./src/app.py", "../decoy.py", str(tmp_path / "decoy.py")],
        GitRepo(tmp_path),
    )

    assert selected == [".github/workflows/ci.yml", "src/app.py"]


def test_select_files_for_task_handles_nul_delimited_git_paths(temp_git_repo):
    repo = temp_git_repo
    subprocess.run(["git", "config", "core.quotePath", "true"], cwd=repo, check=True)
    names = ["tiedostot/pää.py", "a spaced name.py"]
    if os.name != "nt":
        names.extend(["kolon:12:polku.py", "rivi\nvaihto.py", "nimi\\polku.py"])
    for name in [*names, "decoy.py"]:
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        keyword = "target.py" if name in names else "targetXpy"
        path.write_text(f"# use {keyword}\n", encoding="utf-8")
    subprocess.run(["git", "add", "--", *names, "decoy.py"], cwd=repo, check=True)

    selected = select_files_for_task(repo, "Korjaa target.py.", ["README.md"], GitRepo(repo))

    assert selected == ["README.md", *sorted(names)]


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


def test_native_and_atlas_select_related_files_on_the_same_task(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    tracked = [
        "app.py", "caller.py", "worker.py", "helper.py", "test_a.py", "test_app.py",
        "candidate.py", "settings.json", ".hidden.py",
    ]
    for name in [*tracked, "untracked.py"]:
        (repo / name).write_text("", encoding="utf-8")
    (repo / "app.py").write_text("def greet(): pass\n", encoding="utf-8")
    (repo / "candidate.py").write_text("from app import greet\ngreet()\n", encoding="utf-8")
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
    graph = build_repo_map(repo).python_graph
    native_status = []
    atlas_status = []
    native = select_files_for_task(
        repo, "", ["app.py"], git, max_files=4, python_graph=graph, on_status=native_status.append,
    )
    comparison = select_files_for_task(
        repo, "", ["app.py"], git, max_files=4, python_graph=graph,
        atlas_path=script, on_status=atlas_status.append,
    )

    assert native == ["app.py", "candidate.py"]
    assert native_status[0].startswith("Python graph added candidate.py")
    assert comparison == ["app.py", "caller.py", "helper.py", "test_app.py"]
    assert "test_app.py" in atlas_status[0]


def test_atlas_failure_preserves_keyword_selection(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "app.py").touch()
    (repo / "related.py").touch()
    git = GitRepo(repo)
    monkeypatch.setattr(git, "grep_paths", lambda keyword: ["related.py"])
    statuses = []
    result = select_files_for_task(repo, "target", ["app.py"], git,
                                   atlas_path=repo / "atlas.py", on_status=statuses.append)

    assert result == ["app.py", "related.py"]
    assert "Continuing with keyword search" in statuses[0]


def test_native_python_graph_reuses_map_and_finds_callers_and_tests(tmp_path, monkeypatch):
    files = {
        "src/pkg/__init__.py": "",
        "src/pkg/service.py": "def process():\n    return 1\n",
        "src/pkg/consumer.py": "from .service import process as run\n\ndef entry():\n    return run()\n",
        "src/pkg/worker.py": "import pkg.service as service\nservice.process()\n",
        "tests/test_service.py": "from pkg import service\nassert service.process() == 1\n",
        "z-old.log": "service Update\n",
    }
    for name, source in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")
    from forgepath.core import context

    parse = context.parse_python
    parsed = []

    def count_parse(source, path, **kwargs):
        parsed.append(path)
        return parse(source, path, **kwargs)

    monkeypatch.setattr(context, "parse_python", count_parse)
    graph = build_repo_map(tmp_path).python_graph
    git = GitRepo(tmp_path)
    monkeypatch.setattr(git, "grep_paths", lambda _: ["z-old.log"])
    statuses = []
    baseline = select_files_for_task(tmp_path, "Update service", ["src/pkg/service.py"], git)
    selected = select_files_for_task(
        tmp_path, "Update service", [], git, max_files=5, python_graph=graph, on_status=statuses.append,
    )
    assert baseline == ["src/pkg/service.py", "z-old.log"]
    assert selected == [
        "src/pkg/service.py", "src/pkg/worker.py", "tests/test_service.py",
        "src/pkg/consumer.py", "z-old.log",
    ]
    assert len(parsed) == len(set(parsed)) == 5
    assert all("call" in message and "service.py (process)" in message for message in statuses)
    assert select_files_for_task(tmp_path, "Rename process", [], git, python_graph=graph)[:4] == selected[:4]


def test_native_graph_omits_ambiguous_calls_and_module_names(tmp_path):
    files = {
        "service.py": "def run():\n    pass\n",
        "duplicate.py": "def run():\n    pass\n",
        "src/duplicate.py": "def run():\n    pass\n",
        "user.py": (
            "from service import run as execute\n"
            "from duplicate import run as unresolved\n"
            "def local(execute):\n    execute()\n"
            "def dynamic(obj):\n    obj.run()\n"
            "unresolved()\n"
            "execute()\n"
            "execute = lambda: None\n"
        ),
    }
    for name, source in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")
    graph = build_repo_map(tmp_path).python_graph
    assert [(edge.source, edge.target, edge.kind, edge.line) for edge in graph.edges] == [
        ("user.py", "service.py", "import", 1),
    ]


def test_native_graph_prioritizes_task_related_symbols_over_earlier_helper_calls(tmp_path):
    files = {
        "context.py": (
            "def select_files_for_task():\n    pass\n"
            "def _should_ignore():\n    pass\n"
            "def read_files_for_context():\n    pass\n"
        ),
        "search.py": "from context import _should_ignore\n_should_ignore()\n",
        "index.py": "from context import _should_ignore\n_should_ignore()\n",
        "reader.py": "from context import read_files_for_context\nread_files_for_context()\n",
        "engine.py": "from context import select_files_for_task\n\ndef run():\n    select_files_for_task()\n",
        "orchestrator.py": "from context import select_files_for_task\n\ndef run():\n    select_files_for_task()\n",
        "test_context.py": "from context import select_files_for_task\n\ndef test_it():\n    select_files_for_task()\n",
    }
    for name, content in files.items():
        (tmp_path / name).write_text(content, encoding="utf-8")
    graph = build_repo_map(tmp_path).python_graph
    task = "Update context selection"
    result = select_files_for_task(tmp_path, task, ["context.py"], GitRepo(tmp_path), 4, python_graph=graph)
    assert result == ["context.py", "engine.py", "orchestrator.py", "test_context.py"]


def test_build_repo_map_caps_summary_during_scan(tmp_path, monkeypatch):
    from forgepath.core import context as ctx

    monkeypatch.setenv('XDG_CACHE_HOME', str(tmp_path / 'cache'))
    repo = tmp_path / 'repo'
    repo.mkdir()
    for i in range(30):
        (repo / f'mod_{i:02d}.py').write_text(f'def f_{i}():\n    return {i}\n', encoding='utf-8')

    m = ctx.build_repo_map(repo, max_summary_chars=200)
    assert m.file_count == 30
    assert m.python_file_count == 30
    assert len(m.summary) < 500
    assert 'truncated during scan' in m.summary
    # graph facts still collected for python files
    assert m.python_graph is not None


def test_build_repo_map_uses_disk_cache(tmp_path, monkeypatch):
    from forgepath.core import context as ctx

    monkeypatch.setenv('XDG_CACHE_HOME', str(tmp_path / 'cache'))
    repo = tmp_path / 'repo'
    repo.mkdir()
    (repo / 'a.py').write_text('def hello():\n    return 1\n', encoding='utf-8')

    m1 = ctx.build_repo_map(repo)
    m2 = ctx.build_repo_map(repo)
    assert m1.summary == m2.summary
    assert m1.file_count == m2.file_count
    cache_files = list((tmp_path / 'cache' / 'forgepath' / 'repo_cache' / 'repo_map').glob('*.json'))
    assert len(cache_files) == 1

    # Change content -> cache key changes (mtime/size may differ; new cache entry).
    (repo / 'a.py').write_text('def hello2():\n    return 2\n', encoding='utf-8')
    m3 = ctx.build_repo_map(repo)
    assert 'hello2' in m3.summary
    cache_files2 = list((tmp_path / 'cache' / 'forgepath' / 'repo_cache' / 'repo_map').glob('*.json'))
    assert len(cache_files2) == 2
