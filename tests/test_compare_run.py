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
