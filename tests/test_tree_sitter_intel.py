import logging
from pathlib import Path
from threading import local
from types import SimpleNamespace

import pytest

from coding_agent.core import tree_sitter_intel
from coding_agent.core.semantic_index import SemanticIndex


def _node(kind, source, text, children=()):
    start = source.index(text)
    return SimpleNamespace(
        type=kind,
        start_byte=len(source[:start].encode("utf-8")),
        end_byte=len(source[:start + len(text)].encode("utf-8")),
        start_point=(source.count("\n", 0, start), 0),
        children=list(children),
    )


def _use_tree(monkeypatch, *children):
    tree = SimpleNamespace(root_node=SimpleNamespace(type="program", children=children))
    parser = SimpleNamespace(parse=lambda source: tree)
    monkeypatch.setattr(tree_sitter_intel, "_get_language_and_parser", lambda suffix: (None, parser))


def test_extracts_exported_declarations_without_duplicate_chunks(monkeypatch):
    source = "export function foo() {}\nclass C { run() {} }\nfunction a() {} function b() {}\n"
    foo = _node("function_declaration", source, "function foo() {}", [_node("identifier", source, "foo")])
    export = _node("export_statement", source, "export function foo() {}", [foo])
    method = _node("method_definition", source, "run() {}", [_node("property_identifier", source, "run")])
    klass = _node("class_declaration", source, "class C { run() {} }", [_node("identifier", source, "C"), method])
    first = _node("function_declaration", source, "function a() {}")
    second = _node("function_declaration", source, "function b() {}")
    alias = _node("function_definition", source, "function b() {}")
    _use_tree(monkeypatch, export, klass, first, second, alias)

    chunks = tree_sitter_intel.chunk_with_tree_sitter(Path("app.ts"), source)

    assert [chunk["text"] for chunk in chunks] == [
        "function foo() {}", "class C { run() {} }", "function a() {}", "function b() {}",
    ]
    assert chunks[0]["metadata"]["name"] == "foo"
    assert chunks[1]["metadata"]["name"] == "C"


def test_indexes_methods_in_oversized_classes_without_overlapping_prefix(monkeypatch):
    source = "class Big {\n    early() {}\n" + "    // padding ää\n" * 300 + "    later() {}\n}\n"
    early = _node("method_definition", source, "early() {}")
    later = _node("method_definition", source, "later() {}")
    klass = _node("class_declaration", source, source.rstrip("\n"), [early, later])
    _use_tree(monkeypatch, klass)

    chunks = tree_sitter_intel.chunk_with_tree_sitter(Path("app.js"), source)

    assert [chunk["text"] for chunk in chunks] == ["early() {}", "later() {}"]


def test_truncated_chunk_reports_last_line_in_excerpt(tmp_path, monkeypatch):
    header = "function pitkä() {\n"
    excerpt = header + "ä" * (4000 - len(header) - 1) + "\n"
    declaration = excerpt + "return 1;\n}"
    source = "// first line\n" + declaration
    _use_tree(monkeypatch, _node("function_declaration", source, declaration))

    [chunk] = tree_sitter_intel.chunk_with_tree_sitter(Path("app.js"), source)

    assert chunk["text"] == excerpt
    assert chunk["metadata"]["truncated"] is True
    assert (chunk["metadata"]["lineno"], chunk["metadata"]["end_lineno"]) == (2, 3)

    (tmp_path / "app.js").write_text(source, encoding="utf-8")
    index = SemanticIndex(tmp_path)
    assert index.build()["chunks_indexed"] == 1
    [result] = index.query("function")
    assert (result["lineno"], result["end_lineno"]) == (2, 3)


@pytest.mark.parametrize("api", ["constructor", "set_language", "language"])
def test_reuses_parsers_for_supported_api_shapes(monkeypatch, api):
    capsule = object()
    creations = []

    class Language:
        def __init__(self, raw):
            assert raw is capsule

    def create(*args):
        if api == "constructor":
            [language] = args
            assert isinstance(language, Language)
            parser = SimpleNamespace(language=language)
        elif args:
            raise TypeError("legacy constructor")
        else:
            parser = SimpleNamespace(language=None)
            if api == "set_language":
                parser.set_language = lambda lang: setattr(parser, "language", lang)
        creations.append(parser)
        return parser

    modules = {
        "tree_sitter": SimpleNamespace(Language=Language, Parser=create),
        "tree_sitter_javascript": SimpleNamespace(language=lambda: capsule),
    }
    monkeypatch.setattr(tree_sitter_intel, "_PARSERS", local())
    monkeypatch.setattr(tree_sitter_intel, "import_module", modules.__getitem__)

    language, parser = tree_sitter_intel._get_language_and_parser(".js")

    assert parser.language is language
    assert tree_sitter_intel._get_language_and_parser(".jsx") == (language, parser)
    assert creations == [parser]


def test_incompatible_grammar_logs_the_actual_failure(monkeypatch, caplog):
    class Language:
        def __init__(self, raw):
            raise ValueError("incompatible capsule ABI")

    def import_package(name):
        if name == "tree_sitter":
            return SimpleNamespace(Language=Language)
        if name == "tree_sitter_javascript":
            return SimpleNamespace(language=object)
        raise ModuleNotFoundError(name)

    monkeypatch.setattr(tree_sitter_intel, "_PARSERS", local())
    monkeypatch.setattr(tree_sitter_intel, "import_module", import_package)

    with caplog.at_level(logging.DEBUG, logger=tree_sitter_intel.__name__):
        assert tree_sitter_intel.chunk_with_tree_sitter(Path("app.js"), "function f() {}") == []

    assert "tree_sitter_javascript: ValueError: incompatible capsule ABI" in caplog.text
