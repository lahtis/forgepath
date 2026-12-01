import os
import shutil
import subprocess
from pathlib import Path

import pytest

BENCHMARKS = Path(__file__).resolve().parents[1] / "benchmarks"
REPO_FILES = (".gitignore", "README.md", "app.py", "test_app.py")


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True)


@pytest.mark.parametrize("bundled", [True, False], ids=["bundled-unborn-repo", "existing-repo"])
def test_benchmark_runs_in_private_copies(tmp_path, bundled):
    scripts = tmp_path / "agent-compare-tools"
    scripts.mkdir()
    script = scripts / "compare-run.sh"
    shutil.copy2(BENCHMARKS / "agent-compare-tools" / script.name, script)

    source = tmp_path / ("demo-compare" if bundled else "existing-repo")
    source.mkdir()
    for file in REPO_FILES:
        shutil.copy2(BENCHMARKS / "demo-compare" / file, source / file)
    git(source, "init", "-q")
    if not bundled:
        git(source, "add", "--", *REPO_FILES)
        git(source, "-c", "user.name=Tester", "-c", "user.email=test@example.invalid",
            "-c", "commit.gpgsign=false", "commit", "-qm", "Baseline")
    (source / "local-notes.txt").write_text("keep me", encoding="utf-8")
    status_before = git(source, "status", "--porcelain").stdout

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    stub = bin_dir / "forgepath"
    stub.write_text(
        '#!/usr/bin/env bash\n'
        'set -eu\n'
        'if [[ "$1" == --version ]]; then echo test; exit; fi\n'
        '[[ "$1" == --repo && "$2" != "$BENCHMARK_SOURCE" ]]\n'
        '[[ -f "$2/app.py" && ! -e "$2/local-notes.txt" ]]\n'
        '[[ -z "$(git -C "$2" status --porcelain)" ]]\n'
        'printf "%s\\n" "$2" >> "$BENCHMARK_CALLS"\n'
        'touch "$2/generated.txt"\n',
        encoding="utf-8",
    )
    stub.chmod(0o755)
    for command in ("jq", "nvidia-smi"):
        shim = bin_dir / command
        shim.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        shim.chmod(0o755)

    tasks = tmp_path / "tasks.txt"
    tasks.write_text("Update the greeting in app.py.\n", encoding="utf-8")
    output = tmp_path / "results"
    calls = tmp_path / "calls.txt"
    env = dict(
        os.environ,
        PATH=f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        BENCHMARK_SOURCE=str(source),
        BENCHMARK_CALLS=str(calls),
    )
    command = ["bash", str(script), str(source), str(tasks), str(output)]

    result = subprocess.run(command, env=env, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
    copies = calls.read_text(encoding="utf-8").splitlines()
    assert len(copies) == len(set(copies)) == 2
    assert not any(Path(copy).exists() for copy in copies)
    assert git(source, "status", "--porcelain").stdout == status_before
    assert (source / "local-notes.txt").read_text(encoding="utf-8") == "keep me"
    for file in REPO_FILES:
        assert (source / file).read_bytes() == (BENCHMARKS / "demo-compare" / file).read_bytes()
    assert (output / "baseline.bundle").is_file() == bundled

    metadata = (output / "metadata.txt").read_bytes()
    retry = subprocess.run(command, env=env, capture_output=True, text=True)
    assert retry.returncode != 0
    assert "jo käytössä" in retry.stderr
    assert (output / "metadata.txt").read_bytes() == metadata


def test_benchmark_launcher_numbers_runs_and_uses_same_output_for_report(tmp_path):
    root = tmp_path / "source with spaces"
    benchmarks = root / "benchmarks"
    tools = benchmarks / "agent-compare-tools"
    tools.mkdir(parents=True)
    launcher = benchmarks / "run-compare.sh"
    shutil.copy2(BENCHMARKS / launcher.name, launcher)

    reports = root / "docs" / "compare-runs"
    for name in ("1.9", "1.19", "1.99-retry"):
        (reports / name).mkdir(parents=True)
        (reports / name / "keep").touch()

    config = tmp_path / "local settings.toml"
    config.touch()
    (tools / "compare-run.sh").write_text(
        'set -eu\n'
        '[[ "$1" == "$PWD/benchmarks/demo-compare" ]]\n'
        '[[ "$2" == "$PWD/benchmarks/agent-compare-tools/task.txt" ]]\n'
        '[[ "$4" == "$EXPECTED_CONFIG" ]]\n'
        'printf "%s\\n" "$3" > "$3/run-output"\n',
        encoding="utf-8",
    )
    (tools / "analyze.sh").write_text(
        'set -eu\n'
        '[[ "$(cat -- "$1/run-output")" == "$1" ]]\n'
        'touch -- "$1/results.md"\n',
        encoding="utf-8",
    )

    env = dict(os.environ, EXPECTED_CONFIG=str(config))
    for number in (20, 21):
        result = subprocess.run(
            ["bash", str(launcher), config.name],
            cwd=tmp_path, env=env, capture_output=True, text=True,
        )
        assert result.returncode == 0, result.stdout + result.stderr
        assert (reports / f"1.{number}" / "results.md").is_file()
    for name in ("1.9", "1.19", "1.99-retry"):
        assert (reports / name / "keep").is_file()


def test_benchmark_ruff_distinguishes_baseline_new_findings_and_required_repair(tmp_path):
    pytest.importorskip("ruff")

    from forgepath.core.benchmark_ruff import compare_ruff, write_baseline

    repo = tmp_path / "demo-compare"
    repo.mkdir()
    for filename in ("app.py", "test_app.py"):
        shutil.copy2(BENCHMARKS / "demo-compare" / filename, repo / filename)
    baseline = tmp_path / "ruff-baseline.json"
    write_baseline(repo, baseline)
    repair = "07-fix-ruff-i001-in-test-app-py-by-sorting-the-imports"
    feature = "01-in-app-py-add-this-docstring"

    assert compare_ruff(repo, baseline, feature)["verdict"] == "ruff_ok"
    assert compare_ruff(repo, baseline, repair)["verdict"] == "ruff_fail(repair_incomplete)"

    app = repo / "app.py"
    source = app.read_text()
    app.write_text("import os\n\n" + source)
    result = compare_ruff(repo, baseline, feature)
    assert result["verdict"].startswith("ruff_fail(new=")
    assert "F401" in result["summary"]
    assert "use the imported name" in result["summary"]
    assert "test_app.py" not in result["summary"]
    first, rest = source.split("def farewell", 1)
    app.write_text(first + "from typing import Optional\n\ndef farewell" + rest.replace("-> str:", "-> Optional[str]:", 1))
    result = compare_ruff(repo, baseline, feature)
    assert "E402" in result["summary"]
    assert "before the first function" in result["summary"]
    assert "First 15 lines of app.py" in result["summary"]
    assert source.splitlines()[0] in result["summary"]
    assert "requested annotation change as a separate edit" in result["summary"]
    app.write_text(source)

    app.write_text("from typing import Optional\n" + source.replace(
        "def farewell(name: str) -> str:", "def farewell(name: str) -> Optional[str]:",
    ))
    result = compare_ruff(repo, baseline, feature)
    assert "I001" in result["summary"]
    assert "Ruff's exact import-block replacement for app.py" in result["summary"]
    app.write_text(source)

    tests = repo / "test_app.py"
    original_tests = tests.read_text()
    tests.write_text("\n" + original_tests)
    assert compare_ruff(repo, baseline, feature)["verdict"] == "ruff_ok"
    sorted_tests = original_tests.replace("import greet, farewell, shout", "import farewell, greet, shout")
    tests.write_text(sorted_tests)
    assert compare_ruff(repo, baseline, repair)["verdict"] == "ruff_ok"
    tests.write_text(sorted_tests.replace("Hello, Ada!", "Hello, Bob!"))
    assert compare_ruff(repo, baseline, repair)["verdict"] == "ruff_fail(repair_incomplete)"
