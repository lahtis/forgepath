import json
import os

import pytest

from forgepath.cli._providers import _fetch_models
from forgepath.core.errors import ErrorParser
from forgepath.core.errors.providers import MISTRAL, provider_error_config
from forgepath.core.providers import openai_compat
from forgepath.core.providers.openai_compat import (
    ProviderEndpoint,
    ProviderResponseError,
    post_chat_completion_result,
)
from forgepath.core.rate_limits import QuotaSnapshot
from forgepath.core.utils.env import get_env
from forgepath.core.utils.safe_http_common import JSONPostResponse

BASE_URL = "https://api.mistral.ai/v1"
ENDPOINT = ProviderEndpoint("work-model", BASE_URL, "mistral-small-2603")


@pytest.mark.parametrize(("status", "body", "code", "provider_code", "message"), [
    (429, {"object": "error", "code": "3505", "type": "rate_limit_exceeded"},
     "SERVICE_UNAVAILABLE", "3505", None),
    (429, {"error": {"code": 3801, "message": "Capacity"}},
     "SERVICE_UNAVAILABLE", "3801", "Capacity"),
    (401, {"detail": "Invalid API Key"}, "AUTH_FAILED", None, "Invalid API Key"),
    (422, {"detail": [{"loc": ["body", "model"], "msg": "Missing field"}]},
     "INVALID_REQUEST", None, "Missing field"),
    (402, {"code": "2308"}, "QUOTA_EXCEEDED", "2308", None),
    (402, {"code": "2314"}, "QUOTA_EXCEEDED", "2314", None),
    (400, {"code": "1500"}, "INVALID_REQUEST", "1500", None),
    (400, {"code": "3059"}, "REQUEST_TOO_LONG", "3059", None),
    (404, {"code": "9876", "type": "unknown"}, "NOT_FOUND", "9876", None),
    (404, {"detail": "Workflow execution not found", "code": "WF_1100"},
     "NOT_FOUND", "WF_1100", "Workflow execution not found"),
    (500, {"detail": "An error occurred", "code": "WF_1300"},
     "SERVICE_UNAVAILABLE", "WF_1300", "An error occurred"),
])
def test_mistral_error_shapes(status, body, code, provider_code, message):
    config = provider_error_config(ENDPOINT.name, ENDPOINT.base_url)
    assert config is MISTRAL
    error = ErrorParser(ENDPOINT.name, config).parse(body, http_status=status)
    assert (error.code, error.provider_code, error.http_status) == (code, provider_code, status)
    if message is not None:
        assert message in error.message


@pytest.mark.parametrize("wrapped", [False, True])
def test_mistral_json_error_uses_the_same_mapping(monkeypatch, wrapped):
    body = {"object": "error", "code": "3801", "raw_status_code": 429}
    if wrapped:
        body = {"error": {"code": "3801", "raw_status_code": 429}}
    response = JSONPostResponse(
        data=body, http_status=200, retry_after_header="2",
        rate_limit_headers={"retry-after": "2"},
    )
    monkeypatch.setattr(openai_compat, "_post_json_via_safe_utils", lambda *args, **kwargs: response)
    with pytest.raises(ProviderResponseError) as raised:
        post_chat_completion_result(ENDPOINT, "key", "System", "User")
    error = raised.value.normalized
    assert (error.code, error.provider_code) == ("SERVICE_UNAVAILABLE", "3801")
    assert (error.http_status, error.response_http_status, error.retry_after) == (429, 200, 2)


def test_unmarked_raw_status_does_not_turn_success_into_error():
    parser = ErrorParser(ENDPOINT.name, MISTRAL)
    assert parser.parse({"raw_status_code": 429}, http_status=200) is None
    error = parser.parse(
        {"object": "error", "code": "9876", "raw_status_code": 429}, http_status=503,
    )
    assert error.http_status == 503
    assert error.provider_code == "9876"


@pytest.mark.parametrize(("content", "expected"), [
    ("plain text", "plain text"),
    ([{"type": "text", "text": "a"}, {"type": "thinking", "thinking": ["hidden"]},
      {"type": "text", "text": "b"}], "ab"),
    ([{"type": "thinking", "thinking": ["hidden"]}], ""),
])
def test_mistral_chat_returns_only_text(monkeypatch, content, expected):
    response = JSONPostResponse(
        data={"choices": [{"message": {"content": content}}]},
        http_status=200, retry_after_header=None, rate_limit_headers={},
    )
    monkeypatch.setattr(openai_compat, "_post_json_via_safe_utils", lambda *args, **kwargs: response)
    assert post_chat_completion_result(ENDPOINT, "key", "System", "User").content == expected


def test_mistral_window_units_require_explicit_headers():
    snapshot = QuotaSnapshot.from_headers({
        "x-ratelimit-remaining": "1000",
        "x-ratelimit-limit-req-second": "2",
        "x-ratelimit-limit-req-minute": "25",
        "x-ratelimit-remaining-req-minute": "0",
        "x-ratelimit-limit-tokens-minute": "10000",
        "x-ratelimit-remaining-tokens-month": "140",
    }, 100, endpoint=BASE_URL)
    assert [(name, window.period_seconds, window.limit, window.remaining, window.reset)
            for name, window in snapshot.observed_windows()] == [
        ("requests", 1, 2, None, None),
        ("requests", 60, 25, 0, None),
        ("tokens", 60, 10000, None, None),
        ("tokens_month", None, None, 140, None),
    ]
    assert not snapshot.has_long_exhaustion()


def test_live_mistral_chat():
    model = get_env("FORGEPATH_MISTRAL_MODEL")
    if not model:
        pytest.skip("Set FORGEPATH_MISTRAL_MODEL to opt in to a potentially billable Mistral test")
    key = os.environ.get("MISTRAL_API_KEY")
    if not key:
        pytest.fail("MISTRAL_API_KEY is required for the live Mistral test")
    models, _ = _fetch_models(BASE_URL, key, 15)
    assert models is not None, "Mistral model listing failed"
    assert model in models, f"Mistral does not list {model!r} for this workspace"
    endpoint = ProviderEndpoint("mistral", BASE_URL, model)
    try:
        result = post_chat_completion_result(
            endpoint, key, "Keep your answer short.", "Reply with the word OK.",
        )
    except Exception as error:
        pytest.fail(f"Mistral chat failed ({type(error).__name__})", pytrace=False)
    assert result.http_status == 200
    assert result.content.strip()
    assert result.usage and result.usage.get("total_tokens") is not None
    snapshot = QuotaSnapshot.from_headers(result.rate_limit_headers, 0, mistral=True)
    print(json.dumps({
        "model": model,
        "http_status": result.http_status,
        "usage": {field: result.usage.get(field)
                  for field in ("prompt_tokens", "completion_tokens", "total_tokens")},
        "windows": snapshot.trace_fields()["windows"],
        "quota_header_names": sorted(result.rate_limit_headers),
    }))
