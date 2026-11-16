import importlib
from pathlib import Path

import pytest

from coding_agent.core.navigation import navigation_tool_specs


def test_navigation_tool_specs_shape():
    specs = navigation_tool_specs()
    names = {s["name"] for s in specs}
    assert {"goto_definition", "find_references"}.issubset(names)
    for s in specs:
        assert "description" in s and "parameters" in s
        assert s["parameters"]["type"] == "object"


def test_navigation_missing_jedi_raises_runtimeerror(monkeypatch):
    # simulate missing optional dependency
    import coding_agent.core.navigation as nav

    def boom():
        raise RuntimeError("jedi is not installed. Install optional dependency: pip install coding-agent[navigation]")

    monkeypatch.setattr(nav, "_load_jedi", boom)
    with pytest.raises(RuntimeError, match="jedi is not installed"):
        nav.goto_definition("x.py", 1, 0, source="x=1\n")


def test_goto_definition_and_find_references_with_jedi(tmp_path: Path):
    jedi = pytest.importorskip("jedi")
    # simple same-file definition/reference case
    src = "def foo(x):\n    return x + 1\n\nvalue = foo(3)\n"
    p = tmp_path / "m.py"
    p.write_text(src, encoding="utf-8")

    from coding_agent.core.navigation import find_references, goto_definition

    # 'foo' in call on line 4: "value = foo(3)"
    line = 4
    col = src.splitlines()[line - 1].index("foo")
    defs = goto_definition(p, line=line, column=col)
    assert isinstance(defs, list)
    assert any(d.get("name") == "foo" and d.get("line") == 1 for d in defs)

    refs = find_references(p, line=1, column=src.splitlines()[0].index("foo"))
    assert isinstance(refs, list)
    assert any(r.get("line") == 4 for r in refs)
