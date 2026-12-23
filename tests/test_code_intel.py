import ast
from pathlib import Path
from types import SimpleNamespace

import pytest

from forgepath.core import tree_sitter_intel
from forgepath.core.code_intel import (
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


def test_analyze_file_symbols_parses_once(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "xdg-cache"))
    path = tmp_path / "module.py"
    path.write_text("def f():\n    pass\n", encoding="utf-8")
    real_parse = ast.parse
    parsed_paths = []

    def count_parse(source, filename="<unknown>", mode="exec", **kwargs):
        parsed_paths.append(filename)
        return real_parse(source, filename, mode, **kwargs)

    monkeypatch.setattr(ast, "parse", count_parse)
    symbols, error = analyze_file_symbols(path)
    assert error is None
    assert [symbol.name for symbol in symbols] == ["f"]
    assert parsed_paths == [str(path)]


def test_python_bom_is_removed_from_parsing_and_source_spans(tmp_path):
    path = tmp_path / "MODULE.PY"
    definition = 'def lähetä(): return "ääni"'
    path.write_bytes((definition + "\r\n").encode("utf-8-sig"))

    [symbol], error = analyze_file_symbols(path)
    assert error is None
    assert (symbol.name, symbol.lineno, symbol.column_utf8) == ("lähetä", 1, 0)
    assert symbol.end_column_utf8 == len(definition.encode("utf-8"))

    source = path.read_text(encoding="utf-8")
    assert validate_python_syntax(source) == (True, None)
    [chunk] = chunk_by_ast(source, str(path))
    assert chunk["text"] == definition
    assert not validate_python_syntax("\ufeff" + source)[0]


@pytest.mark.parametrize(
    ("error", "validation_message", "symbol_message"),
    [
        (ValueError("source contains null bytes"), "source contains null bytes",
         "syntax-error: source contains null bytes"),
        (SyntaxError("invalid syntax", ("module.py", 2, None, "broken")),
         "invalid syntax (line 2)", "syntax-error: invalid syntax (line 2)"),
        (RecursionError("too deep"), "parse-error: RecursionError: too deep",
         "parse-error: RecursionError: too deep"),
        (MemoryError(), "parse-error: MemoryError", "parse-error: MemoryError"),
    ],
)
def test_parser_exceptions_are_reported(tmp_path, monkeypatch, error, validation_message, symbol_message):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "xdg-cache"))
    path = tmp_path / "module.py"
    path.write_text("pass\n", encoding="utf-8")

    def fail_parse(*args, **kwargs):
        raise error

    monkeypatch.setattr(ast, "parse", fail_parse)
    assert validate_python_syntax("pass\n") == (False, validation_message)
    assert analyze_file_symbols(path) == ([], symbol_message)


def test_python_symbol_hierarchy_matches_chunks_and_summary():
    source = (
        "class Router:\n"
        "    async def complete(self): return 'ääni🙂'\n"
        "class Client:\n"
        "    def complete(self):\n"
        "        def retry():\n"
        "            pass\n"
    )
    symbols = {symbol.qualname: symbol for symbol in list_symbols(source)}
    method = symbols["Router.complete"]
    assert method.name == symbols["Client.complete"].name == "complete"
    assert method.parent_qualname == "Router"
    assert symbols["Client.complete.retry"].parent_qualname == "Client.complete"
    assert method.column_utf8 == 4
    assert method.end_column_utf8 == len(source.splitlines()[1].encode("utf-8"))

    chunks = {chunk["metadata"]["qualname"]: chunk for chunk in chunk_by_ast(source, "module.py")}
    chunk = chunks["Router.complete"]
    assert chunk["text"] == "async def complete(self): return 'ääni🙂'"
    for field in ("name", "qualname", "parent_qualname", "column_utf8", "end_column_utf8"):
        assert chunk["metadata"][field] == method.to_dict()[field]
    summary = format_symbol_summary(list(symbols.values()))
    assert "AsyncFunctionDef Router.complete" in summary
    assert "FunctionDef Client.complete" in summary


def test_tree_sitter_extracts_names_and_chunks_using_utf8_byte_offsets(monkeypatch):
    prefix = "/* ää🙂 */ "
    declaration = 'function lähetä() { return "ää"; }'
    source = prefix + declaration + "\n// next line"
    start = len(prefix.encode("utf-8"))
    name_start = start + len("function ")
    identifier = SimpleNamespace(
        type="identifier",
        start_byte=name_start,
        end_byte=name_start + len("lähetä".encode()),
        children=[],
    )
    function = SimpleNamespace(
        type="function_declaration",
        start_byte=start,
        end_byte=start + len(declaration.encode("utf-8")),
        start_point=(0, start),
        end_point=(0, start + len(declaration.encode("utf-8"))),
        children=[identifier],
    )

    def parse(data):
        assert data == source.encode("utf-8")
        return SimpleNamespace(root_node=SimpleNamespace(type="program", children=[function]))

    monkeypatch.setattr(
        tree_sitter_intel, "_get_language_and_parser",
        lambda suffix: (None, SimpleNamespace(parse=parse)),
    )
    [chunk] = tree_sitter_intel.chunk_with_tree_sitter(Path("source.js"), source)
    assert chunk["metadata"]["name"] == "lähetä"
    assert chunk["text"] == declaration


def test_chunk_by_ast_includes_module_context_decorators_and_signature():
    source = (
        '"""Module doc."""\n'
        "import os\n"
        "from pathlib import Path\n"
        "\n"
        "@decorator\n"
        "def greet(name: str) -> str:\n"
        '    """Say hi."""\n'
        "    return name\n"
        "\n"
        "class C:\n"
        "    @property\n"
        "    def value(self):\n"
        "        return 1\n"
    )
    chunks = chunk_by_ast(source, "mod.py")
    kinds = [c["metadata"]["kind"] for c in chunks]
    assert "Module" in kinds
    mod = next(c for c in chunks if c["metadata"]["kind"] == "Module")
    assert "import os" in mod["text"]
    assert mod["metadata"]["qualname"] == "<module>"

    fn = next(c for c in chunks if c["metadata"]["qualname"] == "greet")
    assert fn["metadata"]["decorators"] == ["decorator"]
    assert fn["metadata"]["signature"].startswith("def greet")

    prop = next(c for c in chunks if c["metadata"]["qualname"] == "C.value")
    assert prop["metadata"]["decorators"] == ["property"]

    summary = format_symbol_summary(list_symbols(source))
    assert "FunctionDef greet (line 6-8) [decorator]" in summary
    assert "FunctionDef C.value" in summary
    assert "[property]" in summary


def test_analyze_python_outline_collects_imports_calls_and_symtable():
    from forgepath.core.code_intel import analyze_python_outline

    source = (
        "import os\n"
        "from math import sqrt as sq\n"
        "\n"
        "def f(x):\n"
        "    return sq(x)\n"
        "\n"
        "class C:\n"
        "    def m(self):\n"
        "        os.getcwd()\n"
        "        return f(1)\n"
    )
    out = analyze_python_outline(source, "x.py")
    assert out["summary"]["imports"] == 2
    assert any(i["module"] == "os" for i in out["imports"])
    callers = out["calls_by_caller"]
    assert "f" in callers
    assert any("sq" in c for c in callers["f"])
    assert "C.m" in callers
    assert any("os.getcwd" in c or "getcwd" in c for c in callers["C.m"])
    assert out["summary"]["scopes"] >= 1
