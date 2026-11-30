from pathlib import Path

from forgepath.core.tools.builtin import create_builtin_tools
from forgepath.core.tools.result import summarize_tool_result


def test_tool_specs_include_routing_metadata(tmp_path: Path):
    reg = create_builtin_tools(tmp_path)
    specs = {s["name"]: s for s in reg.specs()}
    assert specs["read_file"]["priority_group"] == "repo"
    assert specs["git_log"]["priority_group"] == "git"
    assert specs["fetch_docs"]["priority_group"] == "docs"
    assert specs["package_info"]["priority_group"] == "registry"
    assert specs["web_search"]["priority_group"] == "web"
    assert "LAST RESORT" in specs["web_search"]["use_when"] or "last resort" in specs["web_search"]["use_when"].lower()
    assert "run_typecheck" in specs
    assert specs["run_typecheck"]["priority_group"] == "validation"


def test_summarize_tool_result_preserves_metadata_and_truncates():
    text, meta = summarize_tool_result("x", {"a": "b", "freshness": "live", "source_priority": "registry"}, max_chars=10)
    assert meta["truncated"] is True
    assert meta["freshness"] == "live"
    assert meta["source_priority"] == "registry"
    assert "truncated" in text


def test_run_typecheck_returns_observation_structure(tmp_path: Path, monkeypatch):
    reg = create_builtin_tools(tmp_path)
    tool = reg.get("run_typecheck")
    assert tool is not None

    # Force no usable type checker result path deterministically
    from forgepath.core.tools import builtin as builtin_mod

    class R:
        def __init__(self, success=False, returncode=1, stdout="", stderr="No module named pyright", timed_out=False, blocked=False):
            self.success = success
            self.returncode = returncode
            self.stdout = stdout
            self.stderr = stderr
            self.timed_out = timed_out
            self.blocked = blocked

    monkeypatch.setattr(builtin_mod, "run_subprocess", lambda *a, **k: R())
    out = tool.run(path=".")
    assert out["kind"] == "validation_observation"
    assert out["observation"] is True
    assert out["status"] == "unavailable"
    assert out["available"] is False
    assert out["source_priority"] == "local-static-analysis"
    assert out["freshness"] == "current-run"
    assert "attempts" in out


def test_run_tests_returns_validation_observation(tmp_path: Path, monkeypatch):
    reg = create_builtin_tools(tmp_path)
    tool = reg.get("run_tests")
    assert tool is not None
    from forgepath.core.tools import builtin as builtin_mod

    class R:
        success = True
        returncode = 0
        stdout = "1 passed"
        stderr = ""
        timed_out = False
        blocked = False

    monkeypatch.setattr(builtin_mod, "run_subprocess", lambda *a, **k: R())
    out = tool.run(path=None)
    assert out["kind"] == "validation_observation"
    assert out["observation"] is True
    assert out["status"] == "passed"
    assert out["success"] is True
    assert out["returncode"] == 0
    assert "summary" in out


def test_summarize_tool_result_adds_reliability_meta():
    text, meta = summarize_tool_result("package_info", {"source_priority": "package-registry", "freshness": "live-registry", "status": "ok", "version": "1.2.3"}, max_chars=10000)
    assert meta["reliability"] in {"medium", "high", "low"}
    assert meta["confidence"] in {"medium", "high", "low"}
    assert "stale_risk" in meta
    assert meta["version"] == "1.2.3"


def test_builtin_registers_deeper_lsp_and_tsc_tools(tmp_path: Path):
    reg = create_builtin_tools(tmp_path)
    names = {t.name for t in reg.list()}
    assert {
        "lsp_definition", "lsp_references", "lsp_hover",
        "lsp_diagnostics", "lsp_code_actions", "lsp_rename", "lsp_apply_workspace_edit",
        "run_tsc", "run_eslint",
    }.issubset(names)
    specs = {s["name"]: s for s in reg.specs()}
    assert specs["lsp_definition"]["priority_group"] == "repo"
    assert specs["lsp_diagnostics"]["priority_group"] == "repo"
    assert specs["lsp_apply_workspace_edit"]["risk"] == "high"
    assert specs["run_tsc"]["priority_group"] == "validation"
    assert specs["run_eslint"]["priority_group"] == "validation"


def test_lsp_tools_return_not_configured_without_env(tmp_path: Path, monkeypatch):
    monkeypatch.delenv("FORGEPATH_LSP_COMMAND", raising=False)
    reg = create_builtin_tools(tmp_path)
    for name in ("lsp_diagnostics", "lsp_code_actions", "lsp_rename"):
        tool = reg.get(name)
        assert tool is not None
        if name == "lsp_rename":
            out = tool.run(path=".", line=1, column=0, new_name="x")
        elif name == "lsp_code_actions":
            out = tool.run(path=".", line=1, column=0)
        else:
            # create file for diagnostics path validation
            (tmp_path / "a.py").write_text("x=1\n", encoding="utf-8")
            out = tool.run(path="a.py")
        assert out.get("status") in {"not_configured", "error"}


def test_lsp_apply_workspace_edit_applies_repo_scoped_changes(tmp_path: Path):
    (tmp_path / "a.py").write_text("hello\nworld\n", encoding="utf-8")
    reg = create_builtin_tools(tmp_path)
    tool = reg.get("lsp_apply_workspace_edit")
    assert tool is not None
    uri = (tmp_path / "a.py").resolve().as_uri()
    edit = {
        "changes": {
            uri: [
                {
                    "range": {"start": {"line": 0, "character": 0}, "end": {"line": 0, "character": 5}},
                    "newText": "hi",
                }
            ]
        }
    }
    out = tool.run(workspace_edit=edit)
    assert out.get("status") == "ok"
    assert (tmp_path / "a.py").read_text(encoding="utf-8").startswith("hi\n")


def test_lsp_apply_workspace_edit_rejects_escape(tmp_path: Path):
    reg = create_builtin_tools(tmp_path)
    tool = reg.get("lsp_apply_workspace_edit")
    assert tool is not None
    outside = (tmp_path.parent / "outside_lsp_test.txt").resolve().as_uri()
    edit = {"changes": {outside: [{"range": {"start": {"line": 0, "character": 0}, "end": {"line": 0, "character": 0}}, "newText": "x"}]}}
    out = tool.run(workspace_edit=edit)
    assert out.get("status") == "error"


def test_lsp_workspace_edit_uses_utf16_preserves_crlf_and_orders_inserts(tmp_path):
    path = tmp_path / "a.py"
    path.write_bytes("😀abc\r\nlast\r\n".encode("utf-8"))
    tool = create_builtin_tools(tmp_path).get("lsp_apply_workspace_edit")
    start = {"line": 0, "character": 2}
    end = {"line": 0, "character": 3}
    changes = {path.as_uri(): [
        {"range": {"start": start, "end": start}, "newText": "1"},
        {"range": {"start": start, "end": start}, "newText": "2"},
        {"range": {"start": start, "end": end}, "newText": "A"},
    ]}
    assert tool.run(workspace_edit={"changes": changes})["status"] == "ok"
    assert path.read_bytes() == "😀12Abc\r\nlast\r\n".encode("utf-8")


def test_lsp_workspace_edit_rolls_back_successful_and_partial_writes(tmp_path, monkeypatch):
    a, b = (tmp_path / name for name in ("a.py", "b.py"))
    a.write_bytes(b"old a\n")
    b.write_bytes(b"old b\n")
    real_write = Path.write_bytes

    def fail_after_partial_write(path, data):
        if path == b and data == b"new b\n":
            real_write(path, b"partial")
            raise OSError("test write failure")
        return real_write(path, data)

    monkeypatch.setattr(Path, "write_bytes", fail_after_partial_write)
    tool = create_builtin_tools(tmp_path).get("lsp_apply_workspace_edit")
    edit = {"range": {"start": {"line": 0, "character": 0}, "end": {"line": 0, "character": 3}}, "newText": "new"}
    result = tool.run(workspace_edit={"changes": {a.as_uri(): [edit], b.as_uri(): [edit]}})
    assert result["status"] == "error"
    assert a.read_bytes() == b"old a\n"
    assert b.read_bytes() == b"old b\n"


def test_lsp_workspace_edit_rejects_overlapping_edits_before_other_writes(tmp_path):
    a, b = (tmp_path / name for name in ("a.py", "b.py"))
    a.write_bytes(b"old a\n")
    b.write_bytes(b"old b\n")
    tool = create_builtin_tools(tmp_path).get("lsp_apply_workspace_edit")
    edit = {"range": {"start": {"line": 0, "character": 0}, "end": {"line": 0, "character": 3}}, "newText": "new"}
    result = tool.run(workspace_edit={"changes": {a.as_uri(): [edit], b.as_uri(): [edit, edit]}})
    assert result["status"] == "error"
    assert "Overlapping" in result["error"]
    assert a.read_bytes() == b"old a\n"
    assert b.read_bytes() == b"old b\n"


def test_run_eslint_returns_observation_structure(tmp_path: Path, monkeypatch):
    reg = create_builtin_tools(tmp_path)
    tool = reg.get("run_eslint")
    assert tool is not None

    from forgepath.core.tools import builtin as builtin_mod

    class R:
        def __init__(self, success=False, returncode=1, stdout="", stderr="not found", timed_out=False, blocked=False):
            self.success = success
            self.returncode = returncode
            self.stdout = stdout
            self.stderr = stderr
            self.timed_out = timed_out
            self.blocked = blocked

    monkeypatch.setattr(builtin_mod, "run_subprocess", lambda *a, **k: R())
    out = tool.run(path=".")
    assert out["source_priority"] == "local-static-analysis"
    assert out["freshness"] == "current-run"
    assert "attempts" in out



def test_reliability_warns_on_yanked_package():
    result = {
        "source_priority": "package-registry",
        "freshness": "live-registry",
        "status": "ok",
        "version": "1.0.0",
        "yanked": True,
        "name": "pkg",
        "ecosystem": "pypi",
    }
    _text, meta = summarize_tool_result("package_info", result, max_chars=10000)
    assert meta["stale_risk"] == "high"
    assert meta["confidence"] == "low"
    assert any("yanked" in w.lower() for w in meta.get("reliability_warnings", []))


def test_detect_context_conflicts_versions_and_web_mix():
    from forgepath.core.tools.result import detect_context_conflicts

    obs = [
        {"subject_type": "package_or_library", "ecosystem": "pypi", "subject": "demo", "version": "1.0.0", "source_priority": "package-registry"},
        {"subject_type": "package_or_library", "ecosystem": "pypi", "subject": "demo", "version": "2.0.0", "source_priority": "versioned-docs/registry-backed"},
        {"tool": "web_search", "source_priority": "last-resort-external"},
        {"tool": "read_file", "source_priority": "primary (repository code/content)"},
    ]
    conflicts = detect_context_conflicts(obs)
    joined = " | ".join(conflicts)
    assert "Version conflict" in joined
    assert "web information" in joined.lower()
