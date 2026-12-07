from __future__ import annotations

import io
import json
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

from forgepath.cli._parser import main
from forgepath.core.provider_error_policy import load_builtin_error_template


@pytest.mark.parametrize("builtin", [True, False])
def test_error_rule_spec_lint_and_cases_pass(builtin: bool) -> None:
    root = Path(__file__).resolve().parents[1]
    template = root / "error-rules/openai-compatible"
    script = template / "check_errors.py"
    rules = (root / "src/forgepath/data/error-rules/openai-compatible.toml"
             if builtin else template / "errors.default.graph.toml")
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


def test_blueprint_simulation_command_matches_default_cases(monkeypatch, capsys) -> None:
    template = Path(__file__).resolve().parents[1] / "error-rules/openai-compatible"
    rules = tomllib.loads(load_builtin_error_template().decode())
    with (template / "errors.cases.toml").open("rb") as source:
        cases = tomllib.load(source)["case"]

    for case in cases:
        request = json.dumps({"rules": rules, "input": case})
        monkeypatch.setattr(sys, "stdin", io.StringIO(request))
        assert main(["errors", "simulate"]) == 0, case["name"]
        response = json.loads(capsys.readouterr().out)
        assert response["code"] == case["expect_code"], case["name"]
        if "expect_rule" in case:
            assert response["rule_id"] == case["expect_rule"], case["name"]
        if "expect_cooldown" in case:
            assert response["cooldown"] == case["expect_cooldown"], case["name"]
        if case["expect_code"] == rules["fallback"]["code"]:
            assert response["rule_id"] is None


@pytest.mark.parametrize(
    ("provider", "condition", "result"),
    [
        ("example", {"body_code": "legacy"}, "CUSTOM"),
        ("other", {"body_code": "legacy"}, "UNKNOWN_ERROR"),
        ("example", {"body_code_in": ["legacy"]}, "UNKNOWN_ERROR"),
        ("example", {"status_in": [429], "text_contains": ["RATE LIMIT"]}, "CUSTOM"),
        ("example", {"body_code_typo": ["legacy"]}, None),
    ],
)
def test_blueprint_simulation_scopes_custom_rules(monkeypatch, capsys, provider, condition, result) -> None:
    rules = {
        "schema_version": 1,
        "rule": [{"id": "custom", "code": "CUSTOM", "provider": "example", "when": condition}],
        "policy": {"CUSTOM": {"cooldown": "transient"}, "UNKNOWN_ERROR": {}},
        "fallback": {"code": "UNKNOWN_ERROR"},
    }
    data = {"status": 429, "body_code": "LEGACY", "text": "Rate limit exceeded", "provider": provider}
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({"rules": rules, "input": data})))
    exit_code = main(["errors", "simulate"])
    output = capsys.readouterr()
    if result is None:
        assert exit_code == 2
        assert "unknown condition: body_code_typo" in output.err
        assert not output.out
    else:
        assert exit_code == 0
        assert json.loads(output.out)["code"] == result
