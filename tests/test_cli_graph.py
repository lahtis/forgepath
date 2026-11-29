import json

from forgepath.cli._parser import main


def test_graph_export_resolves_dependencies_and_writes_identical_json(tmp_path, monkeypatch):
    repo = tmp_path / "sources"
    repo.mkdir()
    (repo / "caller.py").write_text("from app import greet\ngreet()\n", encoding="utf-8")
    (repo / "app.py").write_text("def greet(): return 'hi'\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    dotenv_calls = []
    monkeypatch.setattr("forgepath.cli._parser.load_global_dotenv", lambda: dotenv_calls.append(1))
    assert main(["graph", "export", "--repo", str(repo)]) == 0
    output = tmp_path / "graph-export.json"
    assert main(["graph", "export", "--repo", str(repo), "-o", "other.json"]) == 0
    assert output.read_bytes() == (tmp_path / "other.json").read_bytes()
    assert not dotenv_calls

    data = json.loads(output.read_bytes())
    assert data["version"] == 1
    assert data["files"] == ["app.py", "caller.py"]
    assert data["definitions"]["greet"] == ["app.py"]
    assert {
        "source": "caller.py", "target": "app.py", "kind": "call",
        "line": 2, "symbol": "greet", "confidence": "resolved_static",
    } in data["edges"]


def test_graph_export_reports_invalid_repo_and_output(tmp_path, capsys):
    missing = tmp_path / "missing"
    assert main(["graph", "export", "--repo", str(missing)]) == 3
    assert "repository directory not found" in capsys.readouterr().err
    assert main(["graph", "export", "--repo", str(tmp_path), "-o", str(tmp_path)]) == 4
    assert "graph export failed" in capsys.readouterr().err
