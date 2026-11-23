import io
import json
import urllib.error

import pytest

from coding_agent.core.errors import ErrorParser, NormalizedError, OPENAI_COMPATIBLE, PROVIDER_CONFIGS
from coding_agent.core.errors.codes import (
    AUTH_FAILED,
    INVALID_REQUEST,
    INVALID_RESPONSE,
    NETWORK_ERROR,
    NOT_FOUND,
    QUOTA_EXCEEDED,
    RATE_LIMIT_EXCEEDED,
    REQUEST_TOO_LONG,
    RESPONSE_TOO_LARGE,
    SECURITY_VIOLATION,
    SERVICE_UNAVAILABLE,
    TIMEOUT,
)
from coding_agent.core.utils import SafeHTTPError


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
    assert err.provider_code in {None, "None", "rate_limit_exceeded"} or err.provider_code == "rate_limit_exceeded"
    assert err.retryable is True
    assert err.temporary is True


def test_parse_http_status_only_uses_provider_mapping():
    parser = ErrorParser("openai", OPENAI_COMPATIBLE)
    err = parser.parse({"not_error": True}, http_status=503)
    assert err is not None
    assert err.code == SERVICE_UNAVAILABLE
    assert err.http_status == 503


def test_parse_successful_http_response_returns_none():
    parser = ErrorParser("openai", OPENAI_COMPATIBLE)
    assert parser.parse({"ok": True}, http_status=200) is None
    assert parser.parse(None, http_status=204) is None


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


def test_classify_provider_error_maps_policy_classes():
    from coding_agent.core.errors.classify import (
        PROVIDER_AUTH,
        PROVIDER_PERMANENT_MODEL,
        PROVIDER_REQUEST_SHAPE,
        PROVIDER_TRANSIENT,
        PROVIDER_UNKNOWN,
        classify_provider_error,
    )
    from coding_agent.core.errors.models import NormalizedError

    assert classify_provider_error(NormalizedError(code="NOT_FOUND", provider="p", message="", http_status=404)) == PROVIDER_PERMANENT_MODEL
    assert classify_provider_error(NormalizedError(code="MODEL_NOT_FOUND", provider="p", message="", http_status=400)) == PROVIDER_PERMANENT_MODEL
    assert classify_provider_error(NormalizedError(code="AUTHENTICATION_ERROR", provider="p", message="", http_status=401)) == PROVIDER_AUTH
    assert classify_provider_error(NormalizedError(code="INVALID_REQUEST", provider="p", message="", http_status=400, temporary=False, retryable=False)) == PROVIDER_PERMANENT_MODEL
    assert classify_provider_error(NormalizedError(code="INVALID_ARGUMENT", provider="p", message="", http_status=400, temporary=False, retryable=False)) == PROVIDER_REQUEST_SHAPE
    assert classify_provider_error(NormalizedError(code="RATE_LIMIT_EXCEEDED", provider="p", message="", http_status=429, temporary=True, retryable=True)) == PROVIDER_TRANSIENT
    assert classify_provider_error(NormalizedError(code="SERVICE_UNAVAILABLE", provider="p", message="", http_status=503, temporary=True, retryable=True)) == PROVIDER_TRANSIENT
    assert classify_provider_error(NormalizedError(code="SOME_NEW", provider="p", message="", http_status=418, temporary=False, retryable=False)) == PROVIDER_UNKNOWN
