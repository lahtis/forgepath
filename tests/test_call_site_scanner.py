from __future__ import annotations

from pathlib import Path

import pytest

from forgepath.core.call_site_scanner import (
    CallSpec,
    find_conflicts,
    merge_results,
    scan_paths,
    scan_source,
)


def test_scan_source_literals_keywords_and_attributes():
    src = '''
import subprocess
subprocess.run(["echo", "hi"], shell=True, check=False)
obj.run("ok")
run(name="x")
'''
    matches, errors = scan_source(
        src,
        [CallSpec(name="run", positional=(0,), keywords=("shell", "check", "name"))],
        file="a.py",
    )
    assert errors == []
    assert len(matches) == 3

    m0 = matches[0]
    assert m0.call_name == "subprocess.run"
    assert m0.literals["arg0"] == ["echo", "hi"]
    assert m0.literals["shell"] is True
    assert m0.literals["check"] is False
    assert any(d.name == "name" and d.reason == "missing_argument" for d in m0.dynamic)

    m1 = matches[1]
    assert m1.call_name == "obj.run"
    assert m1.literals["arg0"] == "ok"

    m2 = matches[2]
    assert m2.call_name == "run"
    assert m2.literals["name"] == "x"


def test_scan_source_reports_dynamic_reasons():
    src = '''
import subprocess
name = "x"
subprocess.run(cmd, shell=flag)
eval(f"print({name})")
os.system("a" + name)
requests.get(url)
'''
    matches, errors = scan_source(
        src,
        [
            {"name": "subprocess.run", "positional": [0], "keywords": ["shell"]},
            {"name": "eval", "positional": [0]},
            {"name": "os.system", "positional": [0]},
            {"name": "requests.get", "positional": [0]},
        ],
        file="b.py",
    )
    assert errors == []
    reasons = {(m.matched_spec, d.name, d.reason) for m in matches for d in m.dynamic}
    assert ("subprocess.run", "arg0", "variable") in reasons
    assert ("subprocess.run", "shell", "variable") in reasons
    assert ("eval", "arg0", "f_string") in reasons
    assert ("os.system", "arg0", "concatenation") in reasons
    assert ("requests.get", "arg0", "variable") in reasons


def test_scan_source_syntax_error_reported_not_raised():
    matches, errors = scan_source("def x(:\n  pass", [{"name": "eval", "positional": [0]}], file="bad.py")
    assert matches == []
    assert len(errors) == 1
    assert errors[0].kind == "syntax_error"
    assert errors[0].file == "bad.py"
    assert errors[0].lineno == 1


def test_scan_paths_skips_dirs_and_is_deterministic(tmp_path: Path):
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "b.py").write_text('eval("b")\n', encoding="utf-8")
    (tmp_path / "pkg" / "a.py").write_text('eval("a")\n', encoding="utf-8")
    (tmp_path / ".venv").mkdir()
    (tmp_path / ".venv" / "ignored.py").write_text('eval("ignored")\n', encoding="utf-8")
    (tmp_path / "__pycache__").mkdir()
    (tmp_path / "__pycache__" / "x.py").write_text('eval("cache")\n', encoding="utf-8")

    r1 = scan_paths([tmp_path], [{"name": "eval", "positional": [0]}])
    r2 = scan_paths([tmp_path], [{"name": "eval", "positional": [0]}])
    assert [m.to_dict() for m in r1.matches] == [m.to_dict() for m in r2.matches]
    assert [m.literals["arg0"] for m in r1.matches] == ["a", "b"]
    assert ".venv" in r1.skipped_dirs
    assert "__pycache__" in r1.skipped_dirs
    assert all("ignored" not in str(m.literals.get("arg0")) for m in r1.matches)


def test_scan_paths_reports_read_decode_errors(tmp_path: Path):
    bad = tmp_path / "bad.py"
    bad.write_bytes(b"\xff\xfe\x00\x00")
    missing = tmp_path / "missing.py"
    result = scan_paths([bad, missing], [{"name": "eval", "positional": [0]}])
    kinds = {e.kind for e in result.errors}
    assert "decode_error" in kinds or "read_error" in kinds
    assert any(e.file.endswith("missing.py") and e.kind == "read_error" for e in result.errors)


def test_merge_results_and_conflicts(tmp_path: Path):
    a = tmp_path / "a.py"
    b = tmp_path / "b.py"
    a.write_text('API_URL = "http://a"\nrequests.get("http://a")\n', encoding="utf-8")
    b.write_text('requests.get("http://b")\n', encoding="utf-8")
    r1 = scan_paths([a], [{"name": "requests.get", "positional": [0], "label": "http_get"}])
    r2 = scan_paths([b], [{"name": "requests.get", "positional": [0], "label": "http_get"}])
    merged = merge_results([r1, r2, r1])
    assert len(merged.matches) == 2
    conflicts = find_conflicts(merged.matches, key_fields=["matched_spec"])
    assert conflicts
    assert conflicts[0]["arg"] == "arg0"
    assert sorted(conflicts[0]["values"]) == ["http://a", "http://b"]


def test_scan_source_missing_argument_reason():
    matches, errors = scan_source('subprocess.run(shell=True)\n', [{"name": "run", "positional": [0], "keywords": ["shell"]}])
    assert errors == []
    assert len(matches) == 1
    m = matches[0]
    assert m.literals["shell"] is True
    assert any(d.name == "arg0" and d.reason == "missing_argument" for d in m.dynamic)

def test_dynamic_reason_attribute_and_function_call():
    src = """
obj.method(x.attr)
obj.method(get_value())
"""
    matches, errors = scan_source(src, [{"name": "method", "positional": [0]}], file="c.py")
    assert errors == []
    assert [d.reason for m in matches for d in m.dynamic] == ["attribute", "function_call"]


def test_code_intel_wrapper(tmp_path: Path):
    from forgepath.core.code_intel import scan_python_call_sites

    f = tmp_path / "a.py"
    f.write_text("eval('1')\n", encoding="utf-8")
    out = scan_python_call_sites([str(tmp_path)], [{"name": "eval", "positional": [0]}])
    assert out["summary"]["match_count"] == 1
    assert out["matches"][0]["literals"]["arg0"] == "1"


def test_builtin_python_call_sites_tool(tmp_path: Path):
    from forgepath.core.tools.builtin import create_builtin_tools

    (tmp_path / "a.py").write_text("subprocess.run(cmd, shell=True)\n", encoding="utf-8")
    reg = create_builtin_tools(tmp_path)
    out = reg.execute("python_call_sites", {"path": ".", "specs": [{"name": "run", "keywords": ["shell"], "positional": [0]}]})
    assert out["status"] == "ok"
    assert out["summary"]["match_count"] == 1
    m = out["matches"][0]
    assert m["literals"]["shell"] is True
    assert any(d["reason"] == "variable" for d in m["dynamic"])
