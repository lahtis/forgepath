from __future__ import annotations

import subprocess
import sys
import tomllib
from pathlib import Path

import pytest


@pytest.mark.parametrize("filename", ["errors.default.toml", "errors.default.graph.toml"])
def test_error_rule_spec_lint_and_cases_pass(filename: str) -> None:
    root = Path(__file__).resolve().parents[1]
    template = root / "error-rules/openai-compatible"
    script = template / "check_errors.py"
    rules = template / filename
    cases = template / "errors.cases.toml"
    with rules.open("rb") as source:
        metadata = tomllib.load(source)
    assert metadata["schema_version"] == 1
    assert metadata["kind"] == "openai_compatible"
    proc = subprocess.run(
        [sys.executable, "-I", str(script), str(rules), str(cases)],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "OK:" in proc.stdout
