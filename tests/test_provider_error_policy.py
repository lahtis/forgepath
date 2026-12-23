from __future__ import annotations

import hashlib
import json
import os
import tomllib
from pathlib import Path

import pytest

from forgepath.core.config import AgentConfig, write_config_file
from forgepath.core.errors.models import NormalizedError
from forgepath.core.observability import end_request, start_request
from forgepath.core.provider_error_policy import (
    BUILTIN_ERROR_TEMPLATE,
    ProviderErrorPolicy,
    load_builtin_error_template,
    parse_provider_error_template,
)
from forgepath.core.router import ModelRouter
from forgepath.core.utils import SafeHTTPError
from forgepath.core.utils.safe_http_common import JSONPostResponse


def _config(reference=BUILTIN_ERROR_TEMPLATE):
    return {
        "providers": {
            "groq": {
                "base_url": "https://api.groq.com/openai/v1",
                "model": "pilot-model",
                "error_policy": "groq-pilot",
            },
            "unbound": {"base_url": "https://unbound.example/v1", "model": "other-model"},
            "backup": {"base_url": "https://backup.example/v1", "model": "backup-model"},
        },
        "roles": {"planner": {"chain": ["unbound", "backup"]}, "coder": {"chain": ["groq", "backup"]}},
        "agent": {
            "load_dotenv": False, "cooldown_seconds": 60, "max_cooldown_seconds": 180,
            "rate_limits": {"enabled": True},
            "state_db": False,
        },
        "router_templates": {
            "groq-pilot": {"provider": "groq", "endpoints": ["groq", "unbound"], "error_template": reference},
        },
    }


@pytest.mark.parametrize(
    ("body", "embedded", "retry_after", "rule_id", "error_code", "cooldown"),
    [
        ({"error": {"code": "FreeUsageLimitError"}}, False, "90", "daily-limit-429", "DAILY_LIMIT_EXCEEDED", 90.0),
        ({"error": {"type": "FreeUsageLimitError"}, "status": 429}, True, "90000",
         "daily-limit-429", "DAILY_LIMIT_EXCEEDED", 86400.0),
        ({}, False, "3", "rate-limit-429", "RATE_LIMIT_EXCEEDED", 60.0),
    ],
)
def test_builtin_pilot_classifies_response_and_uses_backup(
    tmp_path, monkeypatch, body, embedded, retry_after, rule_id, error_code, cooldown,
):
    path = write_config_file(tmp_path / "config.toml", _config())
    router = ModelRouter.from_config(AgentConfig.load(path, read_dotenv=False))
    seen = []
    events = []

    def post(url, *_args, **_kwargs):
        seen.append(url)
        if "api.groq.com" in url:
            if embedded:
                return JSONPostResponse(body, http_status=200, retry_after_header=retry_after)
            raise SafeHTTPError(
                "provider rejected the request", kind="http_status", status_code=429,
                response_body=json.dumps(body), retry_after_header=retry_after,
            )
        return JSONPostResponse({"choices": [{"message": {"content": "ok"}}]}, http_status=200)

    monkeypatch.setattr("forgepath.core.providers.openai_compat._post_json_via_safe_utils", post)
    monkeypatch.setattr("forgepath.core.router.random.uniform", lambda *_args: 1.0)
    monkeypatch.setattr("forgepath.core.router.record_event", lambda event, **fields: events.append((event, fields)))
    trace = start_request()
    try:
        answer = router.complete("coder", "system", "hello")
    finally:
        end_request()

    assert answer.provider_used == "backup"
    assert seen == [
        "https://api.groq.com/openai/v1/chat/completions",
        "https://backup.example/v1/chat/completions",
    ]
    error = trace.records[0]
    assert error.error_code == error_code
    assert error.http_status == 429
    assert error.meta["error_policy"] == "groq-pilot"
    assert error.meta["error_rule"] == rule_id
    if embedded:
        assert error.meta["response_http_status"] == 200
    openings = [fields for event, fields in events if event == "circuit_open"]
    assert [(item["provider"], item["cooldown_seconds"]) for item in openings] == [("groq", cooldown)]


@pytest.mark.parametrize(
    ("status", "body_code", "rule_id", "error_code", "retryable"),
    [
        (429, 3036, "cf-daily-neurons-3036", "DAILY_LIMIT_EXCEEDED", False),
        (429, 3040, "cf-capacity-3040", "SERVICE_UNAVAILABLE", True),
        (403, 5035, "cf-paid-plan-5035", "MODEL_REQUIRES_PAID_PLAN", False),
        (408, 3007, "cf-timeout-3007", "TIMEOUT", True),
        (408, 3008, "cf-aborted-3008", "REQUEST_CANCELLED", True),
        (405, 5019, "cf-deprecated-sdk-5019", "METHOD_NOT_ALLOWED", False),
        (405, 5005, "cf-lora-unsupported-5005", "METHOD_NOT_ALLOWED", False),
        (400, 5007, "cf-model-not-found", "NOT_FOUND", False),
        (404, 3042, "cf-invalid-model-id-3042", "NOT_FOUND", False),
        (410, 5028, "cf-model-deprecated-5028", "MODEL_DEPRECATED", False),
        (403, 5016, "cf-terms-5016", "ACCESS_DENIED", False),
        (403, 5018, "cf-private-model-5018", "ACCESS_DENIED", False),
        (403, 3041, "cf-private-model-3041", "ACCESS_DENIED", False),
        (403, 3023, "cf-account-blocked-3023", "ACCESS_DENIED", False),
        (400, 5004, "cf-invalid-data-5004", "INVALID_REQUEST", False),
        (400, 3039, "cf-finetune-files-missing-3039", "INVALID_REQUEST", False),
        (400, 3003, "cf-incomplete-request-3003", "INVALID_REQUEST", False),
        (413, 3006, "cf-request-too-large-3006", "REQUEST_TOO_LONG", False),
        (405, 9999, "method-not-allowed-405", "METHOD_NOT_ALLOWED", False),
        (429, 9999, "rate-limit-429", "RATE_LIMIT_EXCEEDED", True),
    ],
)
def test_cloudflare_profile_routes_workers_ai_error(
    tmp_path, monkeypatch, status, body_code, rule_id, error_code, retryable,
):
    profile_path = Path(__file__).resolve().parents[1] / "routers" / "cloudflare.toml"
    profile = tomllib.loads(profile_path.read_text(encoding="utf-8"))
    provider = profile["provider"]
    endpoint = provider["id"]
    base_url = provider["base_url"].format(account_id="test-account")
    data = _config()
    data["providers"] = {
        endpoint: {
            "base_url": base_url,
            "model": provider["model"],
            "api_key_env": provider["api_key_env"],
            "error_policy": endpoint,
        },
        "backup": data["providers"]["backup"],
    }
    data["roles"] = {"planner": {"chain": ["backup"]}, "coder": {"chain": [endpoint, "backup"]}}
    data["router_templates"] = {endpoint: {
        "provider": endpoint,
        "endpoints": [endpoint],
        "error_template": profile["template_selection"]["error_template"],
    }}
    path = write_config_file(tmp_path / "config.toml", data)
    router = ModelRouter.from_config(AgentConfig.load(path, read_dotenv=False))
    monkeypatch.setenv(provider["api_key_env"], "test-key")
    normalized_codes = []
    normalize = router._normalize_error

    def observe_normalization(ep, exc):
        error = normalize(ep, exc)
        normalized_codes.append(error.provider_code)
        return error

    def post(url, *_args, **_kwargs):
        if url == f"{base_url}/chat/completions":
            raise SafeHTTPError(
                "provider rejected the request", kind="http_status", status_code=status,
                response_body=json.dumps({
                    "success": False,
                    "errors": [{"code": body_code, "message": "Request failed"}],
                    "result": None,
                }),
            )
        assert url == "https://backup.example/v1/chat/completions"
        return JSONPostResponse({"choices": [{"message": {"content": "ok"}}]}, http_status=200)

    monkeypatch.setattr(router, "_normalize_error", observe_normalization)
    monkeypatch.setattr("forgepath.core.providers.openai_compat._post_json_via_safe_utils", post)
    trace = start_request()
    try:
        assert router.complete("coder", "system", "hello").provider_used == "backup"
    finally:
        end_request()

    assert normalized_codes == [None]
    assert [(record.provider, record.outcome) for record in trace.records] == [
        (endpoint, "failover"),
        ("backup", "success"),
    ]
    error = trace.records[0]
    assert error.error_code == error_code
    assert error.http_status == status
    assert error.meta["error_rule"] == rule_id
    assert error.meta["provider_code"] == str(body_code)
    assert error.meta["retryable"] is retryable


def test_custom_policy_uses_exact_opt_in_and_preserves_backup_path(tmp_path, monkeypatch):
    template = tmp_path / "provider-errors.toml"
    template.write_text(
        """schema_version = 1
kind = "custom"
[parse]
body_code_fields = ["failure.slug"]
[[rule]]
id = "known-gateway"
provider = "groq"
code = "SERVICE_UNAVAILABLE"
when = { status = 503, body_code_in = ["pause"] }
[policy.SERVICE_UNAVAILABLE]
cooldown = "none"
retry_after = "ignore"
"""
    )
    config_path = write_config_file(tmp_path / "config.toml", _config(template.name))
    cfg = AgentConfig.load(config_path, read_dotenv=False)
    assert cfg.to_dict()["router_templates"]["groq-pilot"]["error_template"] == template.name
    assert cfg.to_dict()["providers"]["groq"]["error_policy"] == "groq-pilot"
    router = ModelRouter.from_config(cfg)
    monkeypatch.setattr("forgepath.core.router.random.uniform", lambda *_args: 1.0)

    def post(url, *_args, **_kwargs):
        if "backup.example" in url:
            return JSONPostResponse({"choices": [{"message": {"content": "ok"}}]}, http_status=200)
        raise SafeHTTPError(
            "provider rejected the request", kind="http_status", status_code=503,
            response_body='{"failure":{"slug":"pause"}}', retry_after_header="90",
        )

    monkeypatch.setattr("forgepath.core.providers.openai_compat._post_json_via_safe_utils", post)
    trace = start_request()
    try:
        assert router.complete("coder", "system", "hello").provider_used == "backup"
        assert router.complete("planner", "system", "hello").provider_used == "backup"
    finally:
        end_request()

    assert trace.records[0].meta["error_rule"] == "known-gateway"
    assert "retry_after" not in trace.records[0].meta
    assert "error_policy" not in trace.records[2].meta
    assert router._get_health(router.provider_endpoints["groq"]).open_until == 0
    assert router._get_health(router.provider_endpoints["unbound"]).open_until > 0


@pytest.mark.parametrize(
    ("body", "fallback_code", "expected_code"),
    [
        ({"success": False, "errors": [{"code": 3036}], "result": None}, None, "3036"),
        ({"errors": {"0": {"code": 3036}}}, None, "3036"),
        ({"errors": []}, "backup", "backup"),
        ({"errors": [None]}, "backup", "backup"),
        ({"errors": [{"code": True}]}, "backup", "backup"),
        ({"error": {"code": "primary"}, "errors": [{"code": 3036}]}, None, "primary"),
    ],
)
def test_builtin_parse_paths_read_cloudflare_body_code(body, fallback_code, expected_code):
    template = parse_provider_error_template(load_builtin_error_template())
    template["rule"] = [{
        "id": "test-provider-code",
        "provider": "cloudflare",
        "code": "RATE_LIMIT_EXCEEDED",
        "when": {"body_code_in": [expected_code]},
    }]
    policy = ProviderErrorPolicy(BUILTIN_ERROR_TEMPLATE, "cloudflare", template)
    error, match = policy.apply(
        NormalizedError(
            code="UNKNOWN_ERROR",
            provider="cloudflare",
            http_status=429,
            provider_code=fallback_code,
            details={"response": body},
        ),
        http_exception=True,
    )

    assert match is not None
    assert match.rule_id == "test-provider-code"
    assert error.provider_code == expected_code


def test_pinned_policy_fails_validation_if_file_changes(tmp_path):
    rules = tmp_path / "provider-errors.toml"
    rules.write_text('schema_version = 1\nkind = "test"\nrule = []\n[policy]\n')
    data = _config(rules.name)
    data["router_templates"]["groq-pilot"]["error_template_sha256"] = hashlib.sha256(rules.read_bytes()).hexdigest()
    config_path = write_config_file(tmp_path / "config.toml", data)
    assert AgentConfig.load(config_path, read_dotenv=False).providers["groq"].error_policy == "groq-pilot"
    rules.write_text(rules.read_text() + "# edit\n")
    with pytest.raises(ValueError, match="changed since it was selected"):
        AgentConfig.load(config_path, read_dotenv=False)
    del data["providers"]["groq"]["error_policy"]
    write_config_file(config_path, data)
    assert not AgentConfig.load(config_path, read_dotenv=False).provider_error_policies


def test_active_policy_requires_matching_endpoint():
    data = _config()
    data["router_templates"]["groq-pilot"]["endpoints"] = ["unbound"]
    with pytest.raises(ValueError, match="not listed in router template"):
        AgentConfig.from_dict(data)


def test_hot_reload_can_remove_a_policy_without_applying_it_to_other_endpoints(tmp_path):
    data = _config()
    data["agent"]["hot_reload"] = True
    config_path = write_config_file(tmp_path / "config.toml", data)
    router = ModelRouter.from_config(AgentConfig.load(config_path, read_dotenv=False))
    assert router.role_chains["coder"][0].error_policy is not None
    assert router.role_chains["planner"][0].error_policy is None

    before = config_path.stat()
    del data["providers"]["groq"]["error_policy"]
    write_config_file(config_path, data)
    os.utime(config_path, ns=(before.st_atime_ns, before.st_mtime_ns + 1_000_000))
    assert router._reload_config_if_changed()
    assert router.role_chains["coder"][0].error_policy is None


@pytest.mark.parametrize(
    ("case", "status", "body", "headers", "rule_id", "text_misses"),
    [
        ("xkiro", 403, {"error": {"message": "Denied"}},
         {"x-eRrOr-CoDe": "plan_upgrade_required"}, "xkiro-plan-403", []),
        ("xkiro", 403, {"error": {"code": "other"}},
         {"X-Error-Code": "plan_upgrade_required"}, "access-denied-403", []),
        ("xkiro", 403, {"error": {"message": "Denied"}},
         {"X-Error-Code": "plan_upgrade_required", "x-error-code": "other"}, "access-denied-403", []),
        ("openrouter", 503, {"error": {"metadata": {"error_type": "capacity", "provider_code": 3040}}},
         {}, "test-dual-code", []),
        ("openrouter", 503, {"error": {"metadata": {"error_type": "capacity"}}},
         {}, "openrouter-no-provider-503", []),
        ("openrouter", 503, {"error": {"metadata": {"error_type": "other", "provider_code": 3040}}},
         {}, "openrouter-no-provider-503", []),
        ("openrouter", 503, {"error": {"metadata": {"error_type": "capacity", "provider_code": "other"}}},
         {}, "openrouter-no-provider-503", []),
        ("requesty", 429, {"error": {"message": "Too many concurrent requests"}},
         {}, "requesty-concurrency-429", []),
        ("requesty", 429, {"error": {"message": "Example changed wording"}},
         {}, "rate-limit-429", ["requesty-concurrency-429"]),
        ("requesty", 503, {"error": {"message": "Example changed wording"}},
         {}, "service-unavailable-5xx", []),
        ("cohere", 400, {"error": {"message": "Example changed wording"}},
         {}, "invalid-request-400", ["cohere-context-400"]),
        ("ovhcloud", 429, {"error": {"message": "Example changed wording"}},
         {}, "rate-limit-429", ["ovh-rate-429"]),
    ],
)
def test_router_provider_policy_parser_extensions(tmp_path, monkeypatch, case, status, body, headers, rule_id, text_misses):
    import io
    from email.message import Message
    from urllib.error import HTTPError

    from forgepath.core.utils.safe_http import _raise_http_error

    policy_dir = Path(__file__).resolve().parents[1] / "src/forgepath/data/error-rules"
    rules = policy_dir / f"{case}-error-rules.toml"
    if case == "openrouter":
        test_rules = tmp_path / rules.name
        original = rules.read_text(encoding="utf-8")
        test_rules.write_text(original.replace(
            "[[rule]]",
            """[[rule]]
id = "test-dual-code"
when = { status = 503, body_code_in = ["capacity"], provider_code_in = ["3040"] }
code = "SERVICE_UNAVAILABLE"

[[rule]]""",
            1,
        ), encoding="utf-8")
        rules = test_rules
    data = _config(str(rules))
    data["router_templates"]["groq-pilot"]["provider"] = case
    path = write_config_file(tmp_path / "config.toml", data)
    router = ModelRouter.from_config(AgentConfig.load(path, read_dotenv=False))

    def post(url, *_args, **_kwargs):
        if "backup.example" in url:
            return JSONPostResponse({"choices": [{"message": {"content": "ok"}}]}, http_status=200)
        response_headers = Message()
        for name, value in headers.items():
            response_headers[name] = value
        _raise_http_error(HTTPError(
            url, status, "Simulated error", response_headers, io.BytesIO(json.dumps(body).encode()),
        ))

    monkeypatch.setattr("forgepath.core.providers.openai_compat._post_json_via_safe_utils", post)
    trace = start_request()
    try:
        assert router.complete("coder", "system", "hello").provider_used == "backup"
    finally:
        end_request()

    assert [record.outcome for record in trace.records] == ["failover", "success"]
    meta = trace.records[0].meta
    assert meta["error_rule"] == rule_id
    assert meta.get("error_rule_text_misses", []) == text_misses
    assert meta.get("provider_code") not in {"plan_upgrade_required", "3040"}


@pytest.mark.parametrize(
    ("status", "body", "rule_id", "error_code", "cooldown"),
    [
        (401, {}, "auth-failed-401", "AUTH_FAILED", 180.0),
        (403, {"error": {"code": "FreeTierError"}}, "free-tier-403", "AUTH_BLOCKED", 180.0),
        (403, {}, "access-denied-403", "ACCESS_DENIED", 180.0),
        (499, {"error": {"code": "request_cancelled"}}, "request-cancelled-499", "REQUEST_CANCELLED", None),
        (200, {"status": 402, "code": "PAYMENT_UNFUNDED"},
         "blockrun-payment-402", "PAYMENT_METHOD_REQUIRED", 180.0),
        (200, {"status": 402, "code": 403}, "quota-402", "QUOTA_EXCEEDED", 180.0),
    ],
)
def test_blockrun_policy_status_cooldown_and_fallback(tmp_path, monkeypatch, status, body, rule_id, error_code, cooldown):
    rules = Path(__file__).resolve().parents[1] / "src/forgepath/data/error-rules/blockrun-error-rules.toml"
    data = _config(str(rules))
    blockrun_url = "https://blockrun.example/v1"
    endpoint = data["providers"].pop("groq")
    endpoint.update(base_url=blockrun_url, error_policy="blockrun")
    data["providers"]["blockrun"] = endpoint
    data["roles"]["coder"]["chain"] = ["blockrun", "backup"]
    data["router_templates"] = {
        "blockrun": {"provider": "blockrun", "endpoints": ["blockrun"], "error_template": str(rules)},
    }
    path = write_config_file(tmp_path / "config.toml", data)
    router = ModelRouter.from_config(AgentConfig.load(path, read_dotenv=False))
    events = []
    calls = []

    def post(url, *_args, **_kwargs):
        calls.append(url)
        if "backup.example" in url:
            return JSONPostResponse({"choices": [{"message": {"content": "ok"}}]}, http_status=200)
        if status == 200:
            return JSONPostResponse(body, http_status=200)
        raise SafeHTTPError(
            "Simulated BlockRun error", kind="http_status", status_code=status,
            response_body=json.dumps(body), retry_after_header="3",
        )

    monkeypatch.setattr("forgepath.core.providers.openai_compat._post_json_via_safe_utils", post)
    monkeypatch.setattr("forgepath.core.router.record_event", lambda event, **fields: events.append((event, fields)))
    trace = start_request()
    try:
        assert router.complete("coder", "system", "hello").provider_used == "backup"
        if status in {401, 403}:
            assert router.complete("coder", "system", "hello").provider_used == "backup"
    finally:
        end_request()

    assert calls.count(f"{blockrun_url}/chat/completions") == 1
    error = trace.records[0]
    assert error.error_code == error_code
    assert error.meta["error_rule"] == rule_id
    assert error.meta["retryable"] is False
    if status == 200:
        assert error.http_status == 402
        assert error.meta["response_http_status"] == 200
        assert error.meta["provider_code"] == str(body["code"])
    openings = [fields["cooldown_seconds"] for event, fields in events if event == "circuit_open"]
    assert openings == ([] if cooldown is None else [cooldown])


@pytest.mark.parametrize(
    ("status", "code", "message", "rule_id", "error_code", "cooldown"),
    [
        (429, "insufficient_quota", "", "alibaba-token-quota-429", "RATE_LIMIT_EXCEEDED", 60),
        (429, "Throttling.AllocationQuota", "", "alibaba-token-quota-429", "RATE_LIMIT_EXCEEDED", 60),
        (429, "insufficient_quota", "Free allocated quota exceeded.",
         "alibaba-free-allocation-429", "QUOTA_EXCEEDED", 180),
        (429, "insufficient_credits", "", "quota-429", "QUOTA_EXCEEDED", 180),
        (429, "FreeUsageLimitError", "", "daily-limit-429", "DAILY_LIMIT_EXCEEDED", 86400),
        (403, "AllocationQuota.FreeTierOnly", "", "alibaba-free-quota-403", "QUOTA_EXCEEDED", 180),
        (403, "access_denied", "", "access-denied-403", "ACCESS_DENIED", 180),
        (403, "FreeTierError", "", "free-tier-403", "AUTH_BLOCKED", 180),
        (403, "1910", "", "access-denied-403", "ACCESS_DENIED", 180),
        (401, "MissingSessionID", "", "auth-failed-401", "AUTH_FAILED", 180),
        (499, "request_cancelled", "", "request-cancelled-499", "REQUEST_CANCELLED", None),
        (499, "", "Request cancelled.", "request-cancelled-text-499", "REQUEST_CANCELLED", None),
        (499, "", "Other problem.", "fallback", "UNKNOWN_ERROR", None),
        (402, "", "", "quota-402", "QUOTA_EXCEEDED", 180),
        (456, "", "", "quota-456", "QUOTA_EXCEEDED", 180),
        (413, "", "", "request-too-long-413", "REQUEST_TOO_LONG", None),
        (414, "", "", "text-too-long-414", "TEXT_TOO_LONG", None),
        (200, "model_not_found", "", "alibaba-model-404", "NOT_FOUND", 86400),
    ],
)
def test_alibaba_policy_routing(tmp_path, monkeypatch, status, code, message, rule_id, error_code, cooldown):
    rules = Path(__file__).resolve().parents[1] / "src/forgepath/data/error-rules/alibaba-error-rules.toml"
    data = _config(str(rules))
    data["router_templates"] = {
        "alibaba": {"provider": "alibaba", "endpoints": ["alibaba"], "error_template": str(rules)},
    }
    data["providers"] = {
        "alibaba": {
            "base_url": "https://alibaba.example/v1", "model": "test-model", "error_policy": "alibaba",
        },
        "backup": data["providers"]["backup"],
    }
    data["roles"] = {"planner": {"chain": ["backup"]}, "coder": {"chain": ["alibaba", "backup"]}}
    path = write_config_file(tmp_path / "config.toml", data)
    router = ModelRouter.from_config(AgentConfig.load(path, read_dotenv=False))
    events = []

    def post(url, *_args, **_kwargs):
        if "backup.example" in url:
            return JSONPostResponse({"choices": [{"message": {"content": "ok"}}]}, http_status=200)
        if status == 200:
            return JSONPostResponse({"status": 404, "code": code}, http_status=200)
        raise SafeHTTPError(
            "Simulated Alibaba response", kind="http_status", status_code=status,
            response_body=json.dumps({"error": {"code": code, "message": message}}),
        )

    monkeypatch.setattr("forgepath.core.providers.openai_compat._post_json_via_safe_utils", post)
    monkeypatch.setattr("forgepath.core.router.random.uniform", lambda *_args: 1.0)
    monkeypatch.setattr("forgepath.core.router.record_event", lambda event, **fields: events.append((event, fields)))
    trace = start_request()
    try:
        assert router.complete("coder", "system", "hello").provider_used == "backup"
    finally:
        end_request()

    error = trace.records[0]
    assert error.error_code == error_code
    assert error.meta["error_rule"] == rule_id
    if status == 200:
        assert error.http_status == 404
        assert error.meta["response_http_status"] == 200
        assert error.meta["provider_code"] == code
    if error_code in {"AUTH_FAILED", "AUTH_BLOCKED", "ACCESS_DENIED", "REQUEST_CANCELLED", "UNKNOWN_ERROR"}:
        assert error.meta["retryable"] is False
    openings = [fields["cooldown_seconds"] for event, fields in events if event == "circuit_open"]
    assert openings == ([] if cooldown is None else [cooldown])


_PROVIDER_POLICY_DIR = Path(__file__).resolve().parents[1] / "src/forgepath/data/error-rules"
_PROVIDER_POLICY_FILES = sorted(_PROVIDER_POLICY_DIR.glob("*.toml"))


@pytest.mark.parametrize(
    ("template", "status", "code", "message", "rule_id", "error_code", "cooldown"),
    [
        case
        for template in _PROVIDER_POLICY_FILES
        for case in (
            (template, 401, "MissingSessionID", "", "auth-failed-401", "AUTH_FAILED", 180),
            (template, 418, "", "", "fallback", "UNKNOWN_ERROR", None),
        )
        if not (case[2] == "MissingSessionID" and template.stem in {"routeway-error-rules"})
    ] + [
        (template, 499, "", "", "fallback", "UNKNOWN_ERROR", None)
        for template in _PROVIDER_POLICY_FILES
        if template.stem not in {
            "openai-compatible", "naga-error-rules", "routeway-error-rules",
            "exaone-error-rules", "vaaya-error-rules",
            "freeinference-error-rules", "gonkabroker-error-rules", "kenari-error-rules",
            "literouter-error-rules", "munito-error-rules", "nscale-error-rules",
            "orcarouter-error-rules", "tokenharbor-error-rules",
        }
    ] + [
        (_PROVIDER_POLICY_DIR / f"{name}-error-rules.toml", 499, "", "", "request-cancelled-499", "REQUEST_CANCELLED", None)
        for name in (
            "exaone", "vaaya",
            "freeinference", "gonkabroker", "kenari", "literouter",
            "munito", "nscale", "orcarouter", "tokenharbor",
        )
    ] + [
        (_PROVIDER_POLICY_DIR / f"{name}-error-rules.toml", status, code, message, rule_id,
         error_code, cooldown)
        for name, status, code, message, rule_id, error_code, cooldown in (
            ("cheapllm", 429, "insufficient_quota", "", "quota-429", "QUOTA_EXCEEDED", 180),
            ("cheapllm", 429, "FreeUsageLimitError", "", "daily-limit-429", "DAILY_LIMIT_EXCEEDED", 86400),
            ("cheapllm", 429, "", "", "cheapllm-concurrency-429", "CONCURRENCY_LIMIT_EXCEEDED", 5),
            ("cheapllm", 504, "", "", "cheapllm-stall-504", "TIMEOUT", 60),
            ("kilo", 403, "FreeTierError", "", "free-tier-403", "AUTH_BLOCKED", 180),
            ("kilo", 403, "", "", "kilo-org-policy-403", "ACCESS_DENIED", 180),
            ("nvidia", 403, "model_requires_paid_plan", "", "paid-plan-403", "MODEL_REQUIRES_PAID_PLAN", 86400),
            ("nvidia", 422, "endpoint_unavailable", "", "endpoint-unavailable-code", "ENDPOINT_UNAVAILABLE", 60),
            ("nvidia", 422, "", "The endpoint is unavailable", "endpoint-unavailable-text", "ENDPOINT_UNAVAILABLE", 60),
            ("nvidia", 422, "", "", "nvidia-validation-422", "INVALID_REQUEST", None),
            ("regolo", 403, "FreeTierError", "", "free-tier-403", "AUTH_BLOCKED", 180),
            ("regolo", 403, "1910", "", "regolo-permission-403", "ACCESS_DENIED", 180),
            ("infercom", 429, "insufficient_quota", "", "infercom-quota-429", "RATE_LIMIT_EXCEEDED", 60),
            ("sambanova", 429, "insufficient_quota", "", "sambanova-quota-429", "QUOTA_EXCEEDED", 180),
            ("cohere", 402, "", "", "cohere-billing-402", "QUOTA_EXCEEDED", 180),
            ("nous", 402, "", "", "nous-payment-402", "QUOTA_EXCEEDED", 180),
            ("requesty", 404, "", "", "requesty-model-404", "NOT_FOUND", 86400),
            ("requesty", 504, "", "", "requesty-provider-down", "SERVICE_UNAVAILABLE", 60),
            ("openrouter", 503, "", "", "openrouter-no-provider-503", "SERVICE_UNAVAILABLE", 60),
            ("synap", 503, "", "", "synap-capacity-503", "SERVICE_UNAVAILABLE", 60),
        )
    ],
    ids=lambda value: value.stem if isinstance(value, Path) else None,
)
def test_audited_error_template_routes_to_backup(
    tmp_path, monkeypatch, template, status, code, message, rule_id, error_code, cooldown,
):
    provider = tomllib.loads(template.read_text(encoding="utf-8"))["kind"]
    data = _config(str(template))
    data["router_templates"]["groq-pilot"]["provider"] = provider
    data["providers"]["groq"]["base_url"] = "https://provider.example/v1"
    path = write_config_file(tmp_path / "config.toml", data)
    router = ModelRouter.from_config(AgentConfig.load(path, read_dotenv=False))
    events = []

    def post(url, *_args, **_kwargs):
        if "backup.example" in url:
            return JSONPostResponse({"choices": [{"message": {"content": "ok"}}]}, http_status=200)
        assert url == "https://provider.example/v1/chat/completions"
        raise SafeHTTPError(
            "Simulated provider response", kind="http_status", status_code=status,
            response_body=json.dumps({"error": {"code": code, "message": message}}),
        )

    monkeypatch.setattr("forgepath.core.providers.openai_compat._post_json_via_safe_utils", post)
    monkeypatch.setattr("forgepath.core.router.random.uniform", lambda *_args: 1.0)
    monkeypatch.setattr("forgepath.core.router.record_event", lambda event, **fields: events.append((event, fields)))
    trace = start_request()
    try:
        assert router.complete("coder", "system", "hello").provider_used == "backup"
    finally:
        end_request()

    assert [record.outcome for record in trace.records] == ["failover", "success"]
    error = trace.records[0]
    assert error.error_code == error_code
    assert error.meta["error_rule"] == rule_id
    if error_code in {"AUTH_FAILED", "AUTH_BLOCKED", "ACCESS_DENIED", "UNKNOWN_ERROR"}:
        assert error.meta["retryable"] is False
    openings = [fields["cooldown_seconds"] for name, fields in events if name == "circuit_open"]
    assert openings == ([] if cooldown is None else [cooldown])


@pytest.mark.parametrize(
    ("payload", "operation", "selected"),
    [
        ({}, 'op = "not_exists"', True),
        ({"detail": None}, 'op = "not_exists"', False),
        ({"detail": None}, 'op = "is_null"', True),
        ({"detail": ""}, 'op = "is_empty"', True),
        ({"detail": 0}, 'op = "is_empty"', False),
        ({"detail": False}, 'op = "eq", value = 0', False),
        ({"detail": 0}, 'op = "eq", value = 0', True),
        ({"detail": False}, 'op = "type_is", value = "boolean"', True),
        ({"detail": None}, 'op = "exists"', True),
        ({}, 'op = "ne", value = 0', False),
        ({"detail": [False, 1]}, 'op = "contains", value = 0', False),
        ({"detail": [False, 0]}, 'op = "contains", value = 0', True),
        ({"detail": "pre-detail"}, 'op = "starts_with", value = "pre-"', True),
        ({"detail": "pre-detail"}, 'op = "ends_with", value = "-detail"', True),
        ({"detail": 2}, 'op = "in", value = [false, 2]', True),
        ({"detail": 2}, 'op = "not_in", value = [false, 2]', False),
        ({"detail": 2}, 'op = "gt", value = 1', True),
        ({"detail": 2}, 'op = "gte", value = 2', True),
        ({"detail": 2}, 'op = "lt", value = 3', True),
        ({"detail": 2}, 'op = "lte", value = 2', True),
        ({"detail": False}, 'op = "gte", value = 0', False),
    ],
)
def test_typed_provider_profile_routes_with_distinct_values(tmp_path, monkeypatch, capsys, payload, operation, selected):
    rules = tmp_path / "typed-profile.toml"
    rules.write_text(f'''schema_version = 1
kind = "test"

[parse]
trace_paths = true
code_paths = [["absent"], ["invalid"], ["issues", 7, "code"], ["issues", 0, "code"]]
provider_code_paths = [["issues", "0", "upstream"]]
message_paths = [["issues", 0, "message"]]
status_paths = [["issues", 0, "http_status"]]

[[rule]]
id = "typed"
code = "SERVICE_UNAVAILABLE"
[rule.when]
status = 503
body_code_in = ["0"]
provider_code_in = ["17"]
text_contains = "try another model"
fields = [
    {{ source = "body", path = ["issues", 0, "detail"], {operation} }},
    {{ source = "http_status", op = "eq", value = 200 }},
    {{ source = "model", op = "eq", value = "pilot-model" }},
    {{ source = "request", path = ["role"], op = "eq", value = "coder" }},
    {{ source = "exception", path = ["type"], op = "eq", value = "ProviderResponseError" }},
]

[fallback]
code = "UNKNOWN_ERROR"
[policy.SERVICE_UNAVAILABLE]
cooldown = "none"
[policy.UNKNOWN_ERROR]
cooldown = "none"
''', encoding="utf-8")
    config = write_config_file(tmp_path / "config.toml", _config(rules.name))
    router = ModelRouter.from_config(AgentConfig.load(config, read_dotenv=False))
    response_body = {
        "invalid": None,
        "issues": [{"code": 0, "upstream": 17, "http_status": "503", "message": "Try another model", **payload}],
        "choices": [{"message": {"content": "The typed status path should reject this result"}}],
    }

    def post(url, *_args, **_kwargs):
        if "backup.example" in url:
            return JSONPostResponse({"choices": [{"message": {"content": "backup-result"}}]}, http_status=200)
        return JSONPostResponse(response_body, http_status=200)

    monkeypatch.setattr("forgepath.core.providers.openai_compat._post_json_via_safe_utils", post)
    trace = start_request()
    try:
        assert router.complete("coder", "system", "hello").provider_used == "backup"
    finally:
        end_request()

    error = trace.records[0]
    assert error.error_code == ("SERVICE_UNAVAILABLE" if selected else "UNKNOWN_ERROR")
    assert error.meta["error_rule"] == ("typed" if selected else "fallback")
    assert error.http_status == 503
    assert error.meta["response_http_status"] == 200
    assert error.meta["provider_code"] == "0"
    paths = error.meta["error_parser_paths"]
    assert paths["code"]["selected"] == ["issues", 0, "code"]
    assert [entry["state"] for entry in paths["code"]["misses"]] == ["missing", "null", "missing"]
    assert paths["provider_code"]["selected"] == ["issues", "0", "upstream"]
    assert paths["status"]["selected"] == ["issues", 0, "http_status"]
    assert "Try another model" not in repr(paths)
    emitted = [json.loads(line) for line in capsys.readouterr().err.splitlines() if line.startswith("{")]
    logged = next(record["meta"]["error_parser_paths"] for record in emitted if record.get("outcome") == "failover")
    assert json.loads(logged["code"]["misses"][0]["path"]) == ["absent"]


@pytest.mark.parametrize("path", ['["issues", -1]', '["issues", true]', '["issues", 1.5]', '["", 0]', '[]'])
def test_typed_provider_profile_rejects_invalid_extraction_paths(path):
    with pytest.raises(ValueError, match=r"parse\.code_paths"):
        parse_provider_error_template(f'''schema_version = 1
kind = "test"
rule = []
[parse]
code_paths = [{path}]
[policy]
'''.encode())


def test_typed_status_path_detects_error_in_stream(tmp_path, monkeypatch):
    rules = tmp_path / "typed-stream-profile.toml"
    rules.write_text('''schema_version = 1
kind = "test"

[parse]
status_paths = [["status_info", "status"]]

[[rule]]
id = "typed-stream"
code = "SERVICE_UNAVAILABLE"
when = { status = 503 }

[policy.SERVICE_UNAVAILABLE]
cooldown = "none"
''', encoding="utf-8")
    data = _config(rules.name)
    data["agent"]["stream_responses"] = True
    config = write_config_file(tmp_path / "config.toml", data)
    router = ModelRouter.from_config(AgentConfig.load(config, read_dotenv=False))

    def post(url, *_args, **_kwargs):
        yield {"__http_status__": 200, "__rate_limit_headers__": {}}
        if "backup.example" in url:
            yield {"choices": [{"delta": {"content": "backup-result"}}]}
        else:
            yield {"status_info": {"status": 503}}

    monkeypatch.setattr("forgepath.core.providers.openai_compat._post_sse_via_safe_utils", post)
    trace = start_request()
    try:
        assert router.complete("coder", "system", "hello").provider_used == "backup"
    finally:
        end_request()
    assert trace.records[0].meta["error_rule"] == "typed-stream"
    assert trace.records[0].meta["response_http_status"] == 200


@pytest.mark.parametrize(
    ("code", "rule_id", "error_code", "origin_name"),
    [
        ("DEMO_DAILY", "daily-limit-429", "DAILY_LIMIT_EXCEEDED", "provider.toml"),
        ("CUSTOM", "local-rate", "RATE_LIMIT_EXCEEDED", "overrides.toml"),
        ("FreeUsageLimitError", "rate-limit-429", "RATE_LIMIT_EXCEEDED", BUILTIN_ERROR_TEMPLATE),
        ("insufficient_credits", "rate-limit-429", "RATE_LIMIT_EXCEEDED", BUILTIN_ERROR_TEMPLATE),
    ],
)
def test_layered_profile_routes_and_exposes_effective_origins(
    tmp_path, monkeypatch, capsys, code, rule_id, error_code, origin_name,
):
    from forgepath.cli._parser import main

    folders = [tmp_path / name for name in ("templates", "profiles", "local")]
    for folder in folders:
        folder.mkdir()
    templates, profiles, local = folders
    inherited_parser = templates / "parser.toml"
    inherited_parser.write_text('''schema_version = 1
[parse]
code_paths = [["old", "code"]]
message_paths = [["message"]]
''', encoding="utf-8")
    template = templates / "provider.toml"
    template.write_text('''schema_version = 1
extends = "builtin:openai-compatible"
parser_profile = "file:parser.toml"

[[rule]]
id = "daily-limit-429"
when = { status = 429, body_code_in = ["DEMO_DAILY"] }
code = "DAILY_LIMIT_EXCEEDED"

[parse]
trace_paths = true
[policy.RATE_LIMIT_EXCEEDED]
backoff_growth = false
''', encoding="utf-8")
    parser = profiles / "selected.toml"
    parser.write_text('''schema_version = 1
[parse]
body_code_fields = ["envelope.errors.0.code"]
''', encoding="utf-8")
    override = local / "overrides.toml"
    override.write_text('''schema_version = 1
disable_rules = ["quota-429"]

[[rule]]
id = "local-rate"
when = { status = 429, body_code_in = ["CUSTOM"] }
code = "RATE_LIMIT_EXCEEDED"

[policy.RATE_LIMIT_EXCEEDED]
cooldown = "none"
''', encoding="utf-8")
    data = _config("file:templates/provider.toml")
    data["router_templates"]["groq-pilot"].update(
        parser_profile="file:profiles/selected.toml",
        error_overrides="file:local/overrides.toml",
    )
    config_path = write_config_file(tmp_path / "config.toml", data)
    cfg = AgentConfig.load(config_path, read_dotenv=False)
    router = ModelRouter.from_config(cfg)

    def post(url, *_args, **_kwargs):
        if "backup.example" in url:
            return JSONPostResponse({"choices": [{"message": {"content": "ok"}}]}, http_status=200)
        raise SafeHTTPError(
            "Simulated layered error", kind="http_status", status_code=429,
            response_body=json.dumps({"envelope": {"errors": [{"code": code}]}, "old": {"code": "ignored"}}),
        )

    monkeypatch.setattr("forgepath.core.providers.openai_compat._post_json_via_safe_utils", post)
    trace = start_request()
    try:
        assert router.complete("coder", "system", "hello").provider_used == "backup"
    finally:
        end_request()

    error = trace.records[0]
    assert error.error_code == error_code
    assert error.meta["error_rule"] == rule_id
    expected_origin = {
        "provider.toml": str(template), "overrides.toml": str(override),
        BUILTIN_ERROR_TEMPLATE: BUILTIN_ERROR_TEMPLATE,
    }[origin_name]
    assert error.meta["error_policy_origin"]["rule"] == expected_origin
    expected_cooldown_source = BUILTIN_ERROR_TEMPLATE if error_code == "DAILY_LIMIT_EXCEEDED" else str(override)
    assert error.meta["error_policy_origin"]["cooldown"] == expected_cooldown_source

    assert main(["errors", "resolve", "groq", "--config", str(config_path)]) == 0
    resolved = json.loads(capsys.readouterr().out)
    assert resolved["sources"] == [BUILTIN_ERROR_TEMPLATE, str(inherited_parser), str(template), str(parser), str(override)]
    assert resolved["rules"][0]["id"] == "local-rate"
    inherited_ids = [rule["id"] for rule in resolved["rules"][1:]]
    assert inherited_ids.index("daily-limit-429") < inherited_ids.index("rate-limit-429")
    assert resolved["parse"]["body_code_fields"] == ["envelope.errors.0.code"]
    assert "code_paths" not in resolved["parse"]
    assert resolved["origins"]["parse"]["body_code_fields"] == str(parser)
    assert resolved["origins"]["parse"]["message_paths"] == str(inherited_parser)
    assert resolved["origins"]["parse"]["provider_code_fields"] == "core:defaults"
    assert resolved["origins"]["policies"]["RATE_LIMIT_EXCEEDED"]["backoff_growth"] == str(template)
    assert resolved["origins"]["disabled_rules"] == {"quota-429": str(override)}


@pytest.mark.parametrize(
    ("filename", "content", "error"),
    [
        ("child.toml", 'schema_version = 1\nextends = "parent.toml"\n', "inheritance cycle"),
        (
            "child.toml",
            'schema_version = 1\nextends = "builtin:openai-compatible"\ndisable_rules = ["typo"]\n',
            "cannot disable unknown rules",
        ),
        (
            "child.toml",
            'schema_version = 1\nextends = "builtin:openai-compatible"\nparser_profile = "parser.toml"\n',
            "expected a parser profile",
        ),
        ("child.toml", 'schema_version = 2\nextends = "builtin:openai-compatible"\n', "schema_version = 1"),
        (
            "child.toml",
            '''schema_version = 1
extends = "builtin:openai-compatible"
[[rule]]
id = "duplicate"
[[rule]]
id = "duplicate"
''',
            "duplicate rule IDs",
        ),
    ],
)
def test_invalid_layered_policies_fail_before_routing(tmp_path, filename, content, error):
    (tmp_path / "parent.toml").write_text('schema_version = 1\nextends = "child.toml"\n', encoding="utf-8")
    (tmp_path / "parser.toml").write_text('schema_version = 1\nextends = "child.toml"\n[parse]\n', encoding="utf-8")
    (tmp_path / filename).write_text(content, encoding="utf-8")
    path = write_config_file(tmp_path / "config.toml", _config(filename))
    with pytest.raises(ValueError, match=error):
        AgentConfig.load(path, read_dotenv=False)

def test_grexlabs_downstream_429_attempts_classified_as_rate_limit(tmp_path, monkeypatch):
    template = Path(__file__).resolve().parents[1] / "src/forgepath/data/error-rules/grexlabs-error-rules.toml"
    data = _config(str(template))
    data["router_templates"]["groq-pilot"]["provider"] = "grexlabs"
    data["providers"]["groq"]["base_url"] = "https://provider.example/v1"
    path = write_config_file(tmp_path / "config.toml", data)
    router = ModelRouter.from_config(AgentConfig.load(path, read_dotenv=False))
    events = []

    def post(url, *_args, **_kwargs):
        if "backup.example" in url:
            return JSONPostResponse({"choices": [{"message": {"content": "ok"}}]}, http_status=200)
        raise SafeHTTPError(
            "Simulated provider response", kind="http_status", status_code=503,
            response_body=json.dumps({
                "error": "All LLM providers are unavailable. Please retry shortly.",
                "attempts": [
                    {"provider": "kepler", "status": 429, "error": "HTTP 429"},
                    {"provider": "freeai", "status": 429, "error": "HTTP 429"},
                    {"provider": "cehpoint", "status": 0, "error": "timeout"},
                ],
            }),
        )

    monkeypatch.setattr("forgepath.core.providers.openai_compat._post_json_via_safe_utils", post)
    monkeypatch.setattr("forgepath.core.router.random.uniform", lambda *_args: 1.0)
    monkeypatch.setattr("forgepath.core.router.record_event", lambda event, **fields: events.append((event, fields)))
    trace = start_request()
    try:
        assert router.complete("coder", "system", "hello").provider_used == "backup"
    finally:
        end_request()

    error = trace.records[0]
    assert error.error_code == "RATE_LIMIT_EXCEEDED"
    assert error.meta["error_rule"] == "downstream-rate-limit-in-503"
    assert error.meta["retryable"] is True
    openings = [fields["cooldown_seconds"] for name, fields in events if name == "circuit_open"]
    assert openings == [60.0]
