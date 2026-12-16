from __future__ import annotations

import io
import json
import runpy
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

from forgepath.cli._parser import main
from forgepath.core.error_rules import evaluate_error_rules
from forgepath.core.provider_error_policy import (
    load_builtin_error_template,
    parse_provider_error_template,
)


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


def test_all_packaged_error_templates_pass_runtime_validation_and_lint() -> None:
    root = Path(__file__).resolve().parents[1]
    script = root / "error-rules/openai-compatible/check_errors.py"
    lint = runpy.run_path(str(script))["lint"]

    template_dir = root / "src/forgepath/data/error-rules"
    for path in sorted(template_dir.glob("*.toml")):
        data = parse_provider_error_template(path.read_bytes())
        assert lint(data) == [], path.name
    assert (template_dir / "vercel.toml").read_bytes() == (template_dir / "vercel-error-rules.toml").read_bytes()


def test_alibaba_lint_detects_partially_shadowed_code_list() -> None:
    root = Path(__file__).resolve().parents[1]
    script = root / "error-rules/openai-compatible/check_errors.py"
    rules = tomllib.loads((root / "src/forgepath/data/error-rules/alibaba-error-rules.toml").read_text())
    lint = runpy.run_path(str(script))["lint"]
    assert lint(rules) == []

    quota = next(rule for rule in rules["rule"] if rule["id"] == "quota-429")
    quota["when"]["body_code_in"].append("insufficient_quota")

    findings = lint(rules)
    assert len(findings) == 1
    assert all(value in findings[0] for value in ("quota-429", "insufficient_quota", "alibaba-token-quota-429"))


def test_openai_compatible_classification_lock() -> None:
    """Simulation fixtures collected from the current openai-compatible base.

    Locks rule+policy classification so edits are reviewed as intentional
    decisions. The 413/414 split is intentional:
    - 413 payload/context too large (LLM context_length_exceeded case)
      -> REQUEST_TOO_LONG, no cooldown.
    - 414 URI too long (rare) -> TEXT_TOO_LONG, no cooldown.
    Both are request-shape errors with no cooldown. The legacy parser
    DEFAULT_HTTP_CODES maps them differently for historical reasons
    (413->TEXT_TOO_LONG, 414->REQUEST_TOO_LONG); the opt-in data-driven
    policy template is the canonical classification for opted-in providers.
    """
    root = Path(__file__).resolve().parents[1]
    rules = tomllib.loads(load_builtin_error_template().decode())
    cases = tomllib.loads((root / "error-rules/openai-compatible/errors.cases.toml").read_text())["case"]

    seen = []
    for case in cases:
        result = evaluate_error_rules(rules, case)
        seen.append((case["name"], result["code"], result["rule_id"], result["cooldown"]))

    assert seen == [
        ('400 pelkkä status', 'INVALID_REQUEST', 'invalid-request-400', 'none'),
        ('400 invalid_request_error', 'INVALID_REQUEST', 'invalid-request-400', 'none'),
        ('400 MissingSessionID', 'MISSING_SESSION_ID', 'missing-session-id', 'none'),
        ('401 pelkkä status', 'AUTH_FAILED', 'auth-failed-401', 'max'),
        ('401 invalid_api_key', 'AUTH_FAILED', 'auth-failed-401', 'max'),
        ('401 authentication_error', 'AUTH_FAILED', 'auth-failed-401', 'max'),
        ('402 pelkkä status', 'QUOTA_EXCEEDED', 'quota-402', 'max'),
        ('402 InsufficientBalanceError', 'QUOTA_EXCEEDED', 'quota-402', 'max'),
        ('402 insufficient_quota', 'QUOTA_EXCEEDED', 'quota-402', 'max'),
        ('402 ristiriitainen JSON-koodi', 'QUOTA_EXCEEDED', 'quota-402', 'max'),
        ('403 model_requires_paid_plan', 'MODEL_REQUIRES_PAID_PLAN', 'paid-plan-403', 'quarantine'),
        ('403 mistral provider code 1910 requires paid plan', 'MODEL_REQUIRES_PAID_PLAN', 'mistral-plan-required-1910', 'quarantine'),
        ('403 FreeTierError', 'AUTH_BLOCKED', 'free-tier-403', 'max'),
        ('403 permission_error', 'ACCESS_DENIED', 'access-denied-403', 'max'),
        ('403 pelkkä status', 'ACCESS_DENIED', 'access-denied-403', 'max'),
        ('404 model_not_found', 'NOT_FOUND', 'not-found-404', 'quarantine'),
        ('404 pelkkä status', 'NOT_FOUND', 'not-found-404', 'quarantine'),
        ('405 pelkkä status', 'METHOD_NOT_ALLOWED', 'method-not-allowed-405', 'none'),
        ('409 pelkkä status', 'ALREADY_EXISTS', 'already-exists-409', 'none'),
        ('408 pelkkä status', 'TIMEOUT', 'timeout-408', 'transient'),
        ('413 pelkkä status', 'REQUEST_TOO_LONG', 'request-too-long-413', 'none'),
        ('413 context_length_exceeded', 'REQUEST_TOO_LONG', 'request-too-long-413', 'none'),
        ('414 pelkkä status', 'TEXT_TOO_LONG', 'text-too-long-414', 'none'),
        ('422 viesti Endpoint is unavailable', 'ENDPOINT_UNAVAILABLE', 'endpoint-unavailable-text', 'transient'),
        ('422 koodi endpoint_unavailable', 'ENDPOINT_UNAVAILABLE', 'endpoint-unavailable-code', 'transient'),
        ('422 pidempi viesti', 'ENDPOINT_UNAVAILABLE', 'endpoint-unavailable-text', 'transient'),
        ('422 muu viesti', 'INVALID_REQUEST', 'invalid-request-422', 'none'),
        ('422 pelkkä status', 'INVALID_REQUEST', 'invalid-request-422', 'none'),
        ('429 FreeUsageLimitError', 'DAILY_LIMIT_EXCEEDED', 'daily-limit-429', 'service_wait'),
        ('429 free_daily_limit_reached', 'DAILY_LIMIT_EXCEEDED', 'daily-limit-429', 'service_wait'),
        ('429 payment_required', 'QUOTA_EXCEEDED', 'quota-429', 'max'),
        ('429 credit_balance_exhausted', 'QUOTA_EXCEEDED', 'quota-429', 'max'),
        ('429 insufficient_quota', 'QUOTA_EXCEEDED', 'quota-429', 'max'),
        ('429 concurrency_limit_reached', 'CONCURRENCY_LIMIT_EXCEEDED', 'concurrency-429', 'transient'),
        ('429 rate_limit_exceeded', 'RATE_LIMIT_EXCEEDED', 'rate-limit-429', 'transient'),
        ('429 rate_limit', 'RATE_LIMIT_EXCEEDED', 'rate-limit-429', 'transient'),
        ('429 pelkkä status', 'RATE_LIMIT_EXCEEDED', 'rate-limit-429', 'transient'),
        ('456 pelkkä status', 'QUOTA_EXCEEDED', 'quota-456', 'max'),
        ('499 request_cancelled', 'REQUEST_CANCELLED', 'request-cancelled-499', 'none'),
        ('499 viesti request cancelled', 'REQUEST_CANCELLED', 'request-cancelled-499', 'none'),
        ('500 server_error', 'SERVICE_UNAVAILABLE', 'service-unavailable-5xx', 'transient'),
        ('529 overloaded_error', 'SERVICE_UNAVAILABLE', 'service-unavailable-5xx', 'transient'),
        ('502 pelkkä status', 'SERVICE_UNAVAILABLE', 'service-unavailable-5xx', 'transient'),
        ('503 pelkkä status', 'SERVICE_UNAVAILABLE', 'service-unavailable-5xx', 'transient'),
        ('504 pelkkä status', 'SERVICE_UNAVAILABLE', 'service-unavailable-5xx', 'transient'),
        ('tuntematon status', 'UNKNOWN_ERROR', None, 'none'),
    ]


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
