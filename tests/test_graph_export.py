import json
from pathlib import Path

from forgepath.core.graph_export import export_graph
from forgepath.core.python_graph import Dependency, PythonGraph


def test_export_is_deterministic_regardless_of_input_order(tmp_path: Path) -> None:
    edges = (
        Dependency("a.py", "b.py", "import", 1, "", "resolved_static"),
        Dependency("a.py", "b.py", "import", 1, None, "resolved_static"),
        Dependency("a.py", "b.py", "import", 1, None, "candidate"),
        Dependency("a.py", "ää.py", "call", 2, "Foo", "resolved_static"),
    )
    files = ("ää.py", "a.py", "b.py")
    definitions = {"foo": ("ää.py", "b.py"), "bar": ("a.py",)}

    first = PythonGraph(edges, frozenset(files), definitions)
    second = PythonGraph(
        tuple(reversed(edges)),
        frozenset(reversed(files)),
        {name: tuple(reversed(paths)) for name, paths in reversed(list(definitions.items()))},
    )

    output = tmp_path / "graph.json"
    assert export_graph(first, output) == output
    raw = output.read_bytes()
    assert raw == export_graph(second, tmp_path / "other.json").read_bytes()
    assert raw.endswith(b"\n")
    assert "ää.py".encode() in raw
    payload = json.loads(raw)
    assert list(payload) == ["version", "files", "definitions", "edges"]
    assert payload["version"] == 1
    assert payload["files"] == ["a.py", "b.py", "ää.py"]
    assert list(payload["definitions"]) == ["bar", "foo"]
    assert payload["definitions"] == {"bar": ["a.py"], "foo": ["b.py", "ää.py"]}
    assert payload["edges"][0] == {
        "source": "a.py", "target": "b.py", "kind": "import", "line": 1,
        "symbol": None, "confidence": "candidate",
    }
    assert [edge["symbol"] for edge in payload["edges"]] == [None, None, "", "Foo"]
