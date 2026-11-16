from pathlib import Path

from coding_agent.core.tools.builtin import create_builtin_tools
from coding_agent.core.tools.result import summarize_tool_result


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
    from coding_agent.core.tools import builtin as builtin_mod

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
    assert out["source_priority"] == "local-static-analysis"
    assert out["freshness"] == "current-run"
    assert "attempts" in out


def test_summarize_tool_result_adds_reliability_meta():
    text, meta = summarize_tool_result("package_info", {"source_priority": "package-registry", "freshness": "live-registry", "status": "ok", "version": "1.2.3"}, max_chars=10000)
    assert meta["reliability"] in {"medium", "high", "low"}
    assert meta["confidence"] in {"medium", "high", "low"}
    assert "stale_risk" in meta
    assert meta["version"] == "1.2.3"


def test_builtin_registers_deeper_lsp_and_tsc_tools(tmp_path: Path):
    reg = create_builtin_tools(tmp_path)
    names = {t.name for t in reg.list()}
    assert {"lsp_definition", "lsp_references", "lsp_hover", "run_tsc"}.issubset(names)
    specs = {s["name"]: s for s in reg.specs()}
    assert specs["lsp_definition"]["priority_group"] == "repo"
    assert specs["run_tsc"]["priority_group"] == "validation"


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
    from coding_agent.core.tools.result import detect_context_conflicts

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
