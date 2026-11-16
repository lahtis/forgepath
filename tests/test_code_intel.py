from pathlib import Path

from coding_agent.core.code_intel import (
    analyze_file_symbols,
    chunk_by_ast,
    format_symbol_summary,
    list_symbols,
    validate_python_syntax,
)


def test_validate_python_syntax_ok_and_error():
    ok, err = validate_python_syntax("def f():\n    return 1\n")
    assert ok is True
    assert err is None

    ok, err = validate_python_syntax("def f(:\n    pass\n")
    assert ok is False
    assert err is not None


def test_list_symbols_and_format(tmp_path: Path):
    src = '''
class C:
    """cls"""
    def m(self, x):
        return x

def f(y: int) -> int:
    """func"""
    return y
'''
    syms = list_symbols(src, "x.py")
    names = {(s.kind, s.name) for s in syms}
    assert ("ClassDef", "C") in names
    assert ("FunctionDef", "f") in names
    # method also discovered
    assert any(s.name == "m" for s in syms)
    text = format_symbol_summary(syms)
    assert "ClassDef C" in text
    assert "FunctionDef f" in text


def test_chunk_by_ast():
    src = "def a():\n    return 1\n\nclass B:\n    pass\n"
    chunks = chunk_by_ast(src, "f.py")
    assert len(chunks) >= 2
    metas = {c["metadata"]["name"] for c in chunks}
    assert {"a", "B"}.issubset(metas)
    assert all(c["metadata"]["file"] == "f.py" for c in chunks)


def test_analyze_file_symbols_python_and_non_python(tmp_path: Path):
    py = tmp_path / "m.py"
    py.write_text("def z():\n    return 2\n", encoding="utf-8")
    syms, err = analyze_file_symbols(py)
    assert err is None
    assert any(s.name == "z" for s in syms)

    txt = tmp_path / "n.txt"
    txt.write_text("hello", encoding="utf-8")
    syms, err = analyze_file_symbols(txt)
    assert err == "not-python"
    assert syms == []

    bad = tmp_path / "bad.py"
    bad.write_text("def x(:\n  pass", encoding="utf-8")
    syms, err = analyze_file_symbols(bad)
    assert err is not None
    assert "syntax-error" in err
