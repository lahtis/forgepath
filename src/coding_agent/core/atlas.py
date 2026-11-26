"""Optional adapter for a separately installed Code Atlas."""

import json
import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from tempfile import TemporaryDirectory

from .git_ops import GitRepo


MAX_SOURCE_BYTES = 2_000_000
MAX_SNAPSHOT_BYTES = 32_000_000
MAX_SNAPSHOT_FILES = 1_500
MAX_GRAPH_BYTES = 8_000_000
ANALYSIS_TIMEOUT = 45
RELATION_PRIORITY = {
    "symbol_calls": 0,
    "symbol_instantiates": 0,
    "inheritance": 1,
    "import": 2,
}


def _snapshot(root: Path, snapshot: Path, git: GitRepo, ignored: Callable[[Path], bool]) -> set[str]:
    copied: set[str] = set()
    total_bytes = 0
    for name in git.tracked_python_paths():
        path = Path(name)
        if (name in copied or "\\" in name or path.is_absolute() or path.drive
                or ".." in path.parts or any(ord(char) < 32 for char in name)
                or path.suffix != ".py" or ignored(path)):
            continue
        source = root / path
        if source.resolve() != source or not source.is_file():
            continue
        if source.stat().st_size > MAX_SOURCE_BYTES:
            continue
        with source.open("rb") as stream:
            content = stream.read(MAX_SOURCE_BYTES + 1)
        if len(content) > MAX_SOURCE_BYTES:
            continue
        total_bytes += len(content)
        if total_bytes > MAX_SNAPSHOT_BYTES or len(copied) >= MAX_SNAPSHOT_FILES:
            raise ValueError("Python snapshot exceeds the analysis limit")
        target = snapshot / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        copied.add(name)
    return copied


def _read_report(report: Path, limit: int) -> dict:
    if report.is_symlink() or not report.is_file():
        raise ValueError("Missing Atlas report")
    with report.open("rb") as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("Atlas report exceeds the analysis limit")
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("Invalid Atlas report")
    return data


def _rank_neighbors(graph: dict, seeds: list[str], allowed: set[str]) -> list[str]:
    edges = graph.get("edges")
    if graph.get("schema_version") != 3 or not isinstance(edges, list):
        raise ValueError("Unsupported Atlas graph format")
    seed_order = {path: index for index, path in enumerate(seeds)}
    ranks: dict[str, tuple[int, int, int]] = {}
    for edge in edges:
        if not isinstance(edge, dict) or edge.get("confidence_v3") != "resolved_static":
            continue
        source, target, relation = edge.get("source"), edge.get("target"), edge.get("type")
        if not all(isinstance(value, str) for value in (source, target, relation)):
            continue
        if source not in allowed or target not in allowed or relation not in RELATION_PRIORITY:
            continue
        if source not in seed_order and target in seed_order:
            neighbor, seed, direction = source, target, 0
        elif target not in seed_order and source in seed_order:
            neighbor, seed, direction = target, source, 1
        else:
            continue
        rank = (direction, RELATION_PRIORITY[relation], seed_order[seed])
        if neighbor not in ranks or rank < ranks[neighbor]:
            ranks[neighbor] = rank
    return sorted(ranks, key=lambda path: (ranks[path], path))


def _is_test_name(name: str) -> bool:
    return name.startswith("test_") or name.endswith("_test.py")


def _select_neighbors(ranked: list[str], seeds: list[str], limit: int) -> list[str]:
    selected = ranked[:limit]
    seed_names = [Path(path).name for path in seeds]
    if len(selected) < 3 or any(_is_test_name(name) for name in seed_names):
        return selected
    expected_tests = {test for name in seed_names for test in (f"test_{name}", f"{Path(name).stem}_test.py")}
    tests = [path for path in ranked if _is_test_name(Path(path).name)]
    if not tests:
        return selected
    related_test = next((path for path in tests if Path(path).name in expected_tests), tests[0])
    if related_test not in selected:
        # Prefer the module's own test over a test that also imports the module.
        slot = next((i for i, path in enumerate(selected) if _is_test_name(Path(path).name)), len(selected) - 1)
        selected[slot] = related_test
    return selected


def find_related_files(
    atlas_path: Path, root: Path, git: GitRepo, seeds: list[str], ignored: Callable[[Path], bool],
    limit: int,
) -> list[str]:
    """Run Atlas on a bounded snapshot and use only vetted file relationships."""
    script = atlas_path.expanduser().resolve()
    if script.is_relative_to(root) or not script.is_file():
        raise ValueError("Atlas requires a trusted installation outside the target repository")

    with TemporaryDirectory(prefix="coding-agent-atlas-") as temporary:
        work = Path(temporary)
        snapshot = work / "sources"
        output = work / "report"
        snapshot.mkdir()
        allowed = _snapshot(root, snapshot, git, ignored)
        if not any(seed in allowed for seed in seeds):
            return []
        env = {"PATH": os.devnull, "TMPDIR": temporary, "TEMP": temporary, "TMP": temporary}
        if "SystemRoot" in os.environ:
            env["SystemRoot"] = os.environ["SystemRoot"]
        subprocess.run(
            [sys.executable, "-E", "-s", "-S", "-B", str(script),
             "analyze", str(snapshot), "--output", str(output)],
            cwd=work,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=True,
            timeout=ANALYSIS_TIMEOUT,
        )
        integrity = _read_report(output / "GRAPH_INTEGRITY.json", MAX_GRAPH_BYTES)
        if integrity.get("valid") is not True:
            raise ValueError("Atlas graph failed integrity checks")
        ranked = _rank_neighbors(_read_report(output / "graph-index.json", MAX_GRAPH_BYTES), seeds, allowed)
        return _select_neighbors(ranked, seeds, limit)
