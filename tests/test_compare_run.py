import json
import os
import pty
import shutil
import subprocess
from pathlib import Path

import pytest

BENCHMARKS = Path(__file__).resolve().parents[1] / "benchmarks"
REPO_FILES = (".gitignore", "README.md", "app.py", "test_app.py")


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True)


@pytest.mark.parametrize(
    ("bundled", "stop_early"),
    [(True, False), (False, False), (True, True)],
    ids=["bundled-unborn-repo", "existing-repo", "providers-unavailable"],
)
def test_benchmark_runs_in_private_copies(tmp_path, bundled, stop_early):
    if stop_early and shutil.which("jq") is None:
        pytest.skip("jq is required to read benchmark audit events")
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
        'mode=diff\n'
        'for arg in "$@"; do if [[ "$arg" == --edit-mode ]]; then mode=edit; fi; done\n'
        '[[ "$FORGEPATH_TRACE_FILE" == "$BENCHMARK_TRACE" ]]\n'
        'printf \'{"role":"coder","provider":"demo","model":"malli-ä","outcome":"success","mode":"%s"}\\n\' "$mode" >> "$FORGEPATH_TRACE_FILE"\n'
        'touch "$2/generated.txt"\n',
        encoding="utf-8",
    )
    if stop_early:
        with stub.open("a", encoding="utf-8") as stream:
            stream.write(
                'while [[ "$1" != --audit-log ]]; do shift; done\n'
                'printf \'{"event_type":"orchestrate","details":{"terminal_status":"providers_unavailable"}}\\n\' > "$2"\n'
                'exit 4\n'
            )
    stub.chmod(0o755)
    for command in (("nvidia-smi",) if stop_early else ("jq", "nvidia-smi")):
        shim = bin_dir / command
        shim.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        shim.chmod(0o755)

    tasks = tmp_path / "tasks.txt"
    task = "Update the greeting in app.py.\n"
    tasks.write_text(task * (2 if stop_early else 1), encoding="utf-8")
    output = tmp_path / "results"
    calls = tmp_path / "calls.txt"
    env = dict(
        os.environ,
        PATH=f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        BENCHMARK_SOURCE=str(source),
        BENCHMARK_CALLS=str(calls),
        BENCHMARK_TRACE=str(output / "logs" / "benchmark-trace.jsonl"),
    )
    command = ["bash", str(script), str(source), str(tasks), str(output)]

    result = subprocess.run(command, env=env, capture_output=True, text=True)
    assert result.returncode == (4 if stop_early else 0), result.stdout + result.stderr
    if stop_early:
        assert "no coder providers available" in result.stderr
    copies = calls.read_text(encoding="utf-8").splitlines()
    assert len(copies) == len(set(copies)) == (1 if stop_early else 2)
    assert not any(Path(copy).exists() for copy in copies)
    assert git(source, "status", "--porcelain").stdout == status_before
    assert (source / "local-notes.txt").read_text(encoding="utf-8") == "keep me"
    for file in REPO_FILES:
        assert (source / file).read_bytes() == (BENCHMARKS / "demo-compare" / file).read_bytes()
    assert (output / "baseline.bundle").is_file() == bundled

    trace = output / "logs" / "benchmark-trace.jsonl"
    records = [json.loads(line) for line in trace.read_text(encoding="utf-8").splitlines()]
    assert records[:2] == [
        {"event": "benchmark_run", "phase": "preparing"},
        {"event": "benchmark_run", "phase": "running"},
    ]
    if stop_early:
        assert len(records) == 5
    else:
        assert records[-1] == {"event": "benchmark_run", "phase": "tasks_finished"}
    for index, mode in ([(2, "diff")] if stop_early else [(2, "diff"), (5, "edit")]):
        start, call, end = records[index : index + 3]
        assert start == {"event": "benchmark_task", "case": "01", "mode": mode, "phase": "running"}
        [archive] = (output / mode).glob("trace-*.jsonl")
        assert [json.loads(line) for line in archive.read_text(encoding="utf-8").splitlines()] == [call]
        assert call["mode"] == mode and call["model"] == "malli-ä"
        assert end == {**start, "phase": "finished", "exit_code": 4 if stop_early else 0}

    metadata = (output / "metadata.txt").read_bytes()
    retry = subprocess.run(command, env=env, capture_output=True, text=True)
    assert retry.returncode != 0
    assert "jo käytössä" in retry.stderr
    assert (output / "metadata.txt").read_bytes() == metadata


@pytest.mark.parametrize("monitor", [False, True])
def test_benchmark_launcher_numbers_runs_and_uses_same_output_for_report(tmp_path, monitor):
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
        'printf "%s\\n" "$3" > "$3/run-output"\n'
        'if [[ "$EXPECT_MONITOR" == true ]]; then\n'
        '  mkdir -p -- "$3/logs"\n'
        '  touch -- "$3/logs/benchmark-trace.jsonl"\n'
        '  for ((i=0; i<100; i++)); do\n'
        '    if [[ -f "$3/logs/monitor-attached" ]]; then exit 0; fi\n'
        '    sleep 0.02\n'
        '  done\n'
        '  exit 1\n'
        'fi\n',
        encoding="utf-8",
    )
    (tools / "analyze.sh").write_text(
        'set -eu\n'
        '[[ "$(cat -- "$1/run-output")" == "$1" ]]\n'
        'touch -- "$1/results.md"\n',
        encoding="utf-8",
    )

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    python = bin_dir / "python3"
    python.write_text('#!/bin/sh\ntest "$1" = -c\n', encoding="utf-8")
    python.chmod(0o755)
    forgepath = bin_dir / "forgepath"
    forgepath.write_text(
        '#!/usr/bin/env bash\n'
        'set -eu\n'
        '[[ "$1" == monitor && "$2" == "$PWD/docs/compare-runs/"*/logs/benchmark-trace.jsonl ]]\n'
        'for ((i=0; i<100; i++)); do\n'
        '  if [[ -f "$2" ]]; then touch -- "${2%/*}/monitor-attached"; exit 0; fi\n'
        '  sleep 0.02\n'
        'done\n'
        'exit 1\n',
        encoding="utf-8",
    )
    forgepath.chmod(0o755)
    env = dict(
        os.environ, EXPECTED_CONFIG=str(config), EXPECT_MONITOR="true" if monitor else "false",
        PATH=f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        TERM="xterm",
    )
    command = ["bash", str(launcher), *(["--monitor"] if monitor else []), config.name]
    if monitor:
        result = subprocess.run(command, cwd=tmp_path, env=env, capture_output=True, text=True, timeout=10)
        assert result.returncode == 2
        assert "requires an interactive terminal" in result.stderr
        assert not (reports / "1.20").exists()

    for number in (20, 21):
        if monitor:
            master, terminal = pty.openpty()
            try:
                result = subprocess.run(
                    command, cwd=tmp_path, env=env, stdin=terminal, stderr=terminal,
                    stdout=subprocess.PIPE, text=True, timeout=10,
                )
            finally:
                os.close(terminal)
                os.close(master)
        else:
            result = subprocess.run(command, cwd=tmp_path, env=env, capture_output=True, text=True, timeout=10)
        assert result.returncode == 0, (result.stdout, result.stderr)
        assert (reports / f"1.{number}" / "results.md").is_file()
        trace = reports / f"1.{number}" / "logs" / "benchmark-trace.jsonl"
        records = [json.loads(line) for line in trace.read_text(encoding="utf-8").splitlines()]
        assert records[-1]["phase"] == "finished"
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
