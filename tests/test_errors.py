import io
import json
import urllib.error
from email.message import Message

import pytest

from forgepath.core.errors import (
    DEFAULT_HTTP_CODES,
    OPENAI_COMPATIBLE,
    PROVIDER_CONFIGS,
    QUOTA_EXCEEDED,
    ErrorParser,
    NormalizedError,
)
from forgepath.core.errors.codes import (
    ACCESS_DENIED,
    ALREADY_EXISTS,
    AUTH_BLOCKED,
    AUTH_FAILED,
    CONCURRENCY_LIMIT_EXCEEDED,
    DAILY_LIMIT_EXCEEDED,
    ENDPOINT_UNAVAILABLE,
    INVALID_REQUEST,
    INVALID_RESPONSE,
    METHOD_NOT_ALLOWED,
    MISSING_SESSION_ID,
    MODEL_REQUIRES_PAID_PLAN,
    NETWORK_ERROR,
    NOT_FOUND,
    RATE_LIMIT_EXCEEDED,
    REQUEST_CANCELLED,
    REQUEST_TOO_LONG,
    RESPONSE_TOO_LARGE,
    SECURITY_VIOLATION,
    SERVICE_UNAVAILABLE,
    TEXT_TOO_LONG,
    TIMEOUT,
    UNKNOWN_ERROR,
)
from forgepath.core.utils import SafeHTTPError


def test_provider_configs_include_openai_compatible_aliases():
    assert "openai_compatible" in PROVIDER_CONFIGS
    assert "ollama" in PROVIDER_CONFIGS
    assert "openrouter" in PROVIDER_CONFIGS
    assert PROVIDER_CONFIGS["ollama"] is OPENAI_COMPATIBLE
    assert PROVIDER_CONFIGS["openrouter"] is OPENAI_COMPATIBLE
    assert PROVIDER_CONFIGS["generic"] is OPENAI_COMPATIBLE


def test_parse_openai_error_payload_maps_code_and_message():
    parser = ErrorParser("openai", OPENAI_COMPATIBLE)
    payload = {
        "error": {
            "message": "Incorrect API key provided",
            "type": "invalid_request_error",
            "code": "invalid_api_key",
        }
    }
    err = parser.parse(payload, http_status=401)
    assert isinstance(err, NormalizedError)
    assert err.code == AUTH_FAILED
    assert err.provider == "openai"
    assert err.http_status == 401
    assert err.provider_code == "invalid_api_key"
    assert "Incorrect API key" in (err.message or "")


def test_parse_openai_error_payload_maps_type_when_code_unmapped():
    parser = ErrorParser("openai", OPENAI_COMPATIBLE)
    payload = {
        "error": {
            "message": "Rate limit reached",
            "type": "rate_limit_exceeded",
            "code": None,
        }
    }
    err = parser.parse(payload, http_status=429)
    assert err is not None
    assert err.code == RATE_LIMIT_EXCEEDED
    assert err.http_status == 429
    assert err.provider_code == "rate_limit_exceeded"
    assert err.retryable is True
    assert err.temporary is True


def test_parse_http_status_only_uses_provider_mapping():
    parser = ErrorParser("openai", OPENAI_COMPATIBLE)
    err = parser.parse({"not_error": True}, http_status=503)
    assert err is not None
    assert err.code == SERVICE_UNAVAILABLE
    assert err.http_status == 503


@pytest.mark.parametrize(
    ("status", "body", "code", "provider_code", "retryable"),
    [
        (402, None, QUOTA_EXCEEDED, None, False),
        (402, {"error": {"code": "insufficient_quota"}}, QUOTA_EXCEEDED, "insufficient_quota", False),
        (402, {"error": {"code": "insufficient_balance"}}, QUOTA_EXCEEDED, "insufficient_balance", False),
        (402, {"error": {"type": "insufficient_credits"}}, QUOTA_EXCEEDED, "insufficient_credits", False),
        (402, {"type": "invalid_request_error"}, QUOTA_EXCEEDED, "invalid_request_error", False),
        (402, {"error": {"code": "model_not_found"}}, QUOTA_EXCEEDED, "model_not_found", False),
        (402, {"error": {"code": "InsufficientBalanceError"}}, QUOTA_EXCEEDED, "InsufficientBalanceError", False),
        (403, {"type": "error", "error": {"type": "FREETIERERROR"}}, AUTH_BLOCKED, "FREETIERERROR", False),
        (403, {"error": {"code": "model_requires_paid_plan"}}, MODEL_REQUIRES_PAID_PLAN, "model_requires_paid_plan", False),
        (403, {"error": {"type": "permission_error"}}, ACCESS_DENIED, "permission_error", False),
        (422, {"error": {"code": 422, "message": "Endpoint is unavailable."}}, ENDPOINT_UNAVAILABLE, "422", True),
        (422, "Endpoint is unavailable", ENDPOINT_UNAVAILABLE, None, True),
        (422, {"error": "The endpoint is unavailable for this model"}, ENDPOINT_UNAVAILABLE, None, True),
        (422, {"error": {"message": "Invalid temperature"}}, INVALID_REQUEST, None, False),
        (400, {"type": "error", "error": {"type": "MissingSessionID"}}, MISSING_SESSION_ID, "MissingSessionID", False),
        (429, {"error": {"code": 429, "type": "free_daily_limit_reached"}}, DAILY_LIMIT_EXCEEDED, "free_daily_limit_reached", False),
        (429, {"error": {"code": "rate_limit", "type": "free_daily_limit_reached"}}, DAILY_LIMIT_EXCEEDED, "free_daily_limit_reached", False),
        (429, {"error": {"code": "rate_limit_error", "type": "FreeUsageLimitError"}}, DAILY_LIMIT_EXCEEDED, "FreeUsageLimitError", False),
        (429, {"error": {"type": "payment_required"}}, QUOTA_EXCEEDED, "payment_required", False),
        (429, {"error": {"code": "credit_balance_exhausted"}}, QUOTA_EXCEEDED, "credit_balance_exhausted", False),
        (429, {"error": {"code": "future_error"}}, RATE_LIMIT_EXCEEDED, "future_error", True),
        (429, {"code": "concurrency_limit_reached"}, CONCURRENCY_LIMIT_EXCEEDED, "concurrency_limit_reached", True),
        (429, None, RATE_LIMIT_EXCEEDED, None, True),
        (200, {"type": "MissingSessionID"}, MISSING_SESSION_ID, "MissingSessionID", False),
        (200, {"error": {"code": 500}}, UNKNOWN_ERROR, "500", False),
        (503, {"error": {"code": 429}}, SERVICE_UNAVAILABLE, "429", True),
        (529, {"error": {"type": "overloaded_error"}}, SERVICE_UNAVAILABLE, "overloaded_error", True),
    ],
)
def test_provider_status_and_json_codes(status, body, code, provider_code, retryable):
    parser = ErrorParser("opencode", OPENAI_COMPATIBLE)
    error = parser.parse(body, http_status=status)
    assert error is not None
    assert (error.code, error.http_status, error.provider_code) == (code, status, provider_code)
    assert error.retryable is retryable


@pytest.mark.parametrize("response_status", [None, 200])
@pytest.mark.parametrize(
    ("body", "status", "code", "provider_code"),
    [
        ({"code": 429}, 429, RATE_LIMIT_EXCEEDED, "429"),
        ({"status": 429}, 429, RATE_LIMIT_EXCEEDED, "429"),
        ({"code": 402, "error": {"type": "invalid_request_error"}}, 402, QUOTA_EXCEEDED, "invalid_request_error"),
    ],
)
def test_embedded_status_is_used_when_transport_has_no_http_error(
    response_status, body, status, code, provider_code
):
    error = ErrorParser("opencode", OPENAI_COMPATIBLE).parse(
        body, http_status=response_status, retry_after_header="60"
    )
    assert error is not None
    assert (error.code, error.provider_code) == (code, provider_code)
    assert (error.http_status, error.response_http_status) == (status, response_status)
    assert error.retry_after == 60.0
    assert error.retryable is (status == 429)


@pytest.mark.parametrize("config_name", ["openai_compatible", "local"])
def test_nested_numeric_application_code_is_not_http_status(config_name):
    parser = ErrorParser("provider", PROVIDER_CONFIGS[config_name])
    error = parser.parse({"error": {"code": 500, "message": "Application rejected data"}}, http_status=200)
    assert error is not None
    assert (error.code, error.http_status, error.provider_code) == (UNKNOWN_ERROR, 200, "500")
    assert not error.temporary and not error.retryable


def test_quota_and_daily_limit_have_distinct_temporary_flags():
    parser = ErrorParser("opencode", OPENAI_COMPATIBLE)
    assert DEFAULT_HTTP_CODES[402] == QUOTA_EXCEEDED
    quota = parser.parse(http_status=402)
    daily = parser.parse({"error": {"code": "FreeUsageLimitError"}}, http_status=429)
    assert quota is not None and daily is not None
    assert (quota.temporary, quota.retryable) == (False, False)
    assert (daily.temporary, daily.retryable) == (True, False)


def test_parse_successful_http_response_returns_none():
    parser = ErrorParser("openai", OPENAI_COMPATIBLE)
    assert parser.parse({"ok": True}, http_status=200) is None
    assert parser.parse(None, http_status=204) is None
    assert parser.parse({"type": 429}, http_status=200) is None


def test_ollama_string_error_preserves_message_and_uses_http_status():
    parser = ErrorParser("ollama", PROVIDER_CONFIGS["ollama"])
    error = parser.parse({"error": "model 'test' not found"}, http_status=404)
    assert error is not None
    assert (error.code, error.message, error.provider_code) == (
        NOT_FOUND, "model 'test' not found", None
    )


def test_parse_invalid_response():
    parser = ErrorParser("openai", OPENAI_COMPATIBLE)
    err = parser.parse("not json", http_status=200)
    assert err is not None
    assert err.code == INVALID_RESPONSE


def test_parse_safehttperror_kind_mappings():
    parser = ErrorParser("local", OPENAI_COMPATIBLE)
    timeout_err = parser.parse(exception=SafeHTTPError("timed out", kind="timeout"))
    assert timeout_err is not None
    assert timeout_err.code == TIMEOUT
    assert timeout_err.retryable is True

    sec_err = parser.parse(exception=SafeHTTPError("blocked", kind="security"))
    assert sec_err is not None
    assert sec_err.code == SECURITY_VIOLATION

    large_err = parser.parse(exception=SafeHTTPError("too big", kind="response_too_large"))
    assert large_err is not None
    assert large_err.code == RESPONSE_TOO_LARGE

    net_err = parser.parse(exception=SafeHTTPError("net", kind="transport"))
    assert net_err is not None
    assert net_err.code == NETWORK_ERROR


def test_parse_safehttperror_http_status_with_response_body():
    parser = ErrorParser("openai", OPENAI_COMPATIBLE)
    body = json.dumps({"error": {"message": "quota exceeded", "type": "insufficient_quota", "code": "insufficient_quota"}})
    exc = SafeHTTPError("HTTP 429", kind="http_status", status_code=429, response_body=body)
    err = parser.parse(exception=exc)
    assert err is not None
    assert err.code == QUOTA_EXCEEDED
    assert err.http_status == 429
    assert err.provider_code == "insufficient_quota"
    assert "quota exceeded" in (err.message or "")
    assert isinstance(err.details, dict)
    assert err.details.get("kind") == "http_status"


def _http_error(code: int, body: str = "") -> urllib.error.HTTPError:
    return urllib.error.HTTPError(
        url="http://example.test/v1/chat/completions",
        code=code,
        msg="msg",
        hdrs=None,
        fp=io.BytesIO(body.encode("utf-8")),
    )


def test_parse_urllib_httperror_reads_body_and_maps_openai_error():
    parser = ErrorParser("openai", OPENAI_COMPATIBLE)
    body = json.dumps({"error": {"message": "model missing", "type": "invalid_request_error", "code": "model_not_found"}})
    err = parser.parse(exception=_http_error(404, body))
    assert err is not None
    assert err.code == NOT_FOUND
    assert err.http_status == 404
    assert err.provider_code == "model_not_found"
    assert "model missing" in (err.message or "")


def test_parse_urllib_httperror_without_parseable_body_falls_back_to_status():
    parser = ErrorParser("openai", OPENAI_COMPATIBLE)
    err = parser.parse(exception=_http_error(500, "oops"))
    assert err is not None
    assert err.code == SERVICE_UNAVAILABLE
    assert err.http_status == 500


def test_unrecognized_plain_text_error_preserves_provider_diagnostics():
    parser = ErrorParser("opencode", OPENAI_COMPATIBLE)
    message = "Gateway returned a provider-specific error"
    body = message.encode()
    direct = parser.parse(body, http_status=418)
    via_exception = parser.parse(exception=_http_error(418, message))
    assert direct is not None and via_exception is not None
    assert direct.message == via_exception.message == message
    assert direct.details == {"response": message}
    assert via_exception.details is not None and via_exception.details["response"] == body


@pytest.mark.parametrize(
    ("header", "delay"),
    [
        ("120", 120.0),
        ("0", 0.0),
        ("Thu, 01 Jan 1970 00:18:40 GMT", 120.0),
        ("Thu Jan  1 00:18:40 1970", 120.0),
        ("Thu, 01 Jan 1970 00:00:00 GMT", 0.0),
        ("broken", None),
        ("-1", None),
    ],
)
def test_http_error_retry_after(monkeypatch, header, delay):
    monkeypatch.setattr("forgepath.core.errors.parser.time.time", lambda: 1000.0)
    headers = Message()
    headers["retry-after"] = header
    exc = urllib.error.HTTPError("https://example.test", 503, "Busy", headers, io.BytesIO())
    error = ErrorParser("provider", OPENAI_COMPATIBLE).parse(exception=exc)
    assert error is not None
    assert error.retry_after == delay


@pytest.mark.parametrize(
    ("status", "default_code", "compatible_code"),
    [
        (400, INVALID_REQUEST, INVALID_REQUEST),
        (401, AUTH_FAILED, AUTH_FAILED),
        (402, QUOTA_EXCEEDED, QUOTA_EXCEEDED),
        (403, ACCESS_DENIED, ACCESS_DENIED),
        (404, NOT_FOUND, NOT_FOUND),
        (405, METHOD_NOT_ALLOWED, METHOD_NOT_ALLOWED),
        (408, TIMEOUT, TIMEOUT),
        (409, ALREADY_EXISTS, ALREADY_EXISTS),
        (413, TEXT_TOO_LONG, REQUEST_TOO_LONG),
        (414, REQUEST_TOO_LONG, REQUEST_TOO_LONG),
        (422, INVALID_REQUEST, INVALID_REQUEST),
        (429, RATE_LIMIT_EXCEEDED, RATE_LIMIT_EXCEEDED),
        (456, QUOTA_EXCEEDED, QUOTA_EXCEEDED),
        (499, REQUEST_CANCELLED, REQUEST_CANCELLED),
        (500, SERVICE_UNAVAILABLE, SERVICE_UNAVAILABLE),
        (502, SERVICE_UNAVAILABLE, SERVICE_UNAVAILABLE),
        (503, SERVICE_UNAVAILABLE, SERVICE_UNAVAILABLE),
        (504, SERVICE_UNAVAILABLE, SERVICE_UNAVAILABLE),
        (529, SERVICE_UNAVAILABLE, SERVICE_UNAVAILABLE),
    ],
)
def test_http_errors_without_json_body_map_for_default_and_compatible_providers(
    status, default_code, compatible_code
):
    for config, expected in [(None, default_code), (OPENAI_COMPATIBLE, compatible_code)]:
        parser = ErrorParser("provider", config)
        error = parser.parse(exception=_http_error(status, "<html>Proxy error</html>"))
        assert error is not None
        assert (error.code, error.http_status, error.provider_code) == (expected, status, None)


def test_local_provider_treats_bare_http_402_as_quota():
    parser = ErrorParser("local", PROVIDER_CONFIGS["local"])
    error = parser.parse(exception=_http_error(402))
    assert error is not None
    assert error.code == QUOTA_EXCEEDED
    assert error.retryable is False


def test_plain_text_422_endpoint_error_preserves_provider_message():
    parser = ErrorParser("opencode", OPENAI_COMPATIBLE)
    message = "Endpoint is unavailable."
    error = parser.parse(exception=_http_error(422, message))
    assert error is not None
    assert (error.code, error.http_status, error.message) == (ENDPOINT_UNAVAILABLE, 422, message)
    assert error.temporary is True
    assert error.retryable is True


def test_context_length_error_mapping():
    parser = ErrorParser("openai", OPENAI_COMPATIBLE)
    payload = {
        "error": {
            "message": "maximum context length exceeded",
            "type": "invalid_request_error",
            "code": "context_length_exceeded",
        }
    }
    err = parser.parse(payload, http_status=400)
    assert err is not None
    assert err.code == REQUEST_TOO_LONG
    assert err.provider_code == "context_length_exceeded"


def test_generic_exception_timeout_mapping():
    parser = ErrorParser("openai", OPENAI_COMPATIBLE)
    err = parser.parse(exception=TimeoutError("timed out"))
    assert err is not None
    assert err.code == TIMEOUT
    assert err.retryable is True
    assert err.temporary is True


def test_classify_provider_error_prioritizes_normalized_codes():
    from forgepath.core.errors.classify import (
        PROVIDER_AUTH,
        PROVIDER_PERMANENT_MODEL,
        PROVIDER_RATE_LIMIT,
        PROVIDER_REQUEST_SHAPE,
        PROVIDER_TRANSIENT,
        classify_provider_error,
    )

    assert classify_provider_error(NormalizedError(code=NOT_FOUND, provider="p", http_status=400)) == PROVIDER_PERMANENT_MODEL
    assert classify_provider_error(NormalizedError(code=AUTH_FAILED, provider="p", http_status=400)) == PROVIDER_AUTH
    assert classify_provider_error(NormalizedError(code=INVALID_REQUEST, provider="p", http_status=503)) == PROVIDER_REQUEST_SHAPE
    assert classify_provider_error(NormalizedError(code=RATE_LIMIT_EXCEEDED, provider="p", http_status=503)) == PROVIDER_RATE_LIMIT
    assert classify_provider_error(NormalizedError(code=SERVICE_UNAVAILABLE, provider="p", http_status=400)) == PROVIDER_TRANSIENT


def test_classify_provider_error_falls_back_to_http_status_for_unknown_code():
    from forgepath.core.errors.classify import (
        PROVIDER_PERMANENT_MODEL,
        PROVIDER_REQUEST_SHAPE,
        PROVIDER_UNKNOWN,
        classify_provider_error,
    )

    assert classify_provider_error(NormalizedError(code=UNKNOWN_ERROR, provider="p", http_status=400)) == PROVIDER_REQUEST_SHAPE
    assert classify_provider_error(NormalizedError(code=UNKNOWN_ERROR, provider="p", http_status=404)) == PROVIDER_PERMANENT_MODEL
    assert classify_provider_error(NormalizedError(code=UNKNOWN_ERROR, provider="p", http_status=418)) == PROVIDER_UNKNOWN
    assert classify_provider_error(NormalizedError(code=UNKNOWN_ERROR, provider="p")) == PROVIDER_UNKNOWN


def test_provider_configs_include_cohere():
    from forgepath.core.errors.providers import COHERE, provider_error_config

    assert "cohere" in PROVIDER_CONFIGS
    assert PROVIDER_CONFIGS["cohere"] is COHERE
    assert provider_error_config("cohere", "https://api.cohere.ai/compatibility/v1") is COHERE
    assert provider_error_config("my-cohere", "https://example.test/v1") is COHERE


def test_cohere_499_request_cancelled_maps_and_is_retryable():
    from forgepath.core.errors.providers import COHERE

    parser = ErrorParser("cohere", COHERE)
    err = parser.parse({"message": "request cancelled"}, http_status=499)
    assert err is not None
    assert err.code == REQUEST_CANCELLED
    assert err.temporary is True
    assert err.retryable is True


def test_cohere_402_billing_messages_map_to_quota():
    from forgepath.core.errors.providers import COHERE

    parser = ErrorParser("cohere", COHERE)
    payload = {"message": "Please add or update your payment method at https://dashboard.cohere.com/billing?tab=payment to continue"}
    err = parser.parse(payload, http_status=402)
    assert err is not None
    assert err.code == QUOTA_EXCEEDED


def test_cohere_429_trial_and_rate_limit_messages_map():
    from forgepath.core.errors.providers import COHERE

    parser = ErrorParser("cohere", COHERE)
    cases = [
        "You are past the per minute request limit, please wait and try again later.",
        "You are using a Trial key, which is limited to 40 API calls / minute.",
        "trial token rate limit exceeded, limit is 100000 tokens per minute",
        "Please wait and try again later",
    ]
    for msg in cases:
        err = parser.parse({"message": msg}, http_status=429)
        assert err is not None
        assert err.code == RATE_LIMIT_EXCEEDED


def test_cohere_400_too_many_tokens_maps_to_request_too_long():
    from forgepath.core.errors.providers import COHERE

    parser = ErrorParser("cohere", COHERE)
    err = parser.parse(
        {"message": "too many tokens: total number of tokens in the prompt cannot exceed 4081 - received 4292."},
        http_status=400,
    )
    assert err is not None
    assert err.code == REQUEST_TOO_LONG


def test_classify_request_cancelled_as_transient():
    from forgepath.core.errors.classify import PROVIDER_TRANSIENT, classify_provider_error

    err = NormalizedError(code=REQUEST_CANCELLED, provider="cohere", http_status=499, temporary=True, retryable=True)
    assert classify_provider_error(err) == PROVIDER_TRANSIENT


def test_cohere_400_subtype_message_mappings():
    from forgepath.core.errors.providers import COHERE

    parser = ErrorParser("cohere", COHERE)
    cases = [
        ("invalid json syntax: invalid character '\\a' in string literal", INVALID_REQUEST),
        ("schema must be an object", INVALID_REQUEST),
        ("required field name not found in properties", INVALID_REQUEST),
        ("property title must have a type", INVALID_REQUEST),
        ("invalid request: response_format is not supported with RAG.", INVALID_REQUEST),
        ("invalid request: finetuned model is not compatible with RAG functionality", INVALID_REQUEST),
        ("finetuned model with name xyz is not ready for serving", ENDPOINT_UNAVAILABLE),
        ("connectors failed with continue on failure disabled: connector xyz failed with message 'failed to get auth token: user is not authenticated for connector xyz'", ACCESS_DENIED),
        ("too many tokens: size limit exceeded by 11326 tokens. Try using shorter or fewer inputs, or setting prompt_truncation='AUTO'.", REQUEST_TOO_LONG),
    ]
    for msg, expected in cases:
        err = parser.parse({"message": msg}, http_status=400)
        assert err is not None, msg
        assert err.code == expected, msg
    # endpoint unavailable subtype should be retryable/transient
    err = parser.parse({"message": "finetuned model with name xyz is not ready for serving"}, http_status=400)
    assert err is not None
    assert err.temporary is True
    assert err.retryable is True
