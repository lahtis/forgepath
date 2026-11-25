import http.client
import io
import socket
import ssl
from email.message import Message
from unittest.mock import Mock

import pytest

from coding_agent.core.errors import (
    INVALID_RESPONSE,
    NETWORK_ERROR,
    SECURITY_VIOLATION,
    TIMEOUT,
    ErrorParser,
)
from coding_agent.core.utils.safe_http_common import (
    MAX_RESPONSE_BYTES,
    SafeHTTPError,
    extract_retry_after,
    http_status_error,
    read_limited_response,
)


@pytest.mark.parametrize(
    ("headers", "expected"),
    [
        (None, None),
        ({"Content-Type": "application/json"}, None),
        ({"rEtRy-AfTeR": "60"}, "60"),
    ],
)
def test_extract_retry_after_from_mapping(headers, expected):
    assert extract_retry_after(headers) == expected


def test_extract_retry_after_accepts_http_header_objects():
    headers = Message()
    headers["retry-after"] = "120"
    assert extract_retry_after(headers) == "120"


@pytest.mark.parametrize(
    ("failure", "kind", "code"),
    [
        (ssl.SSLError("TLS failure"), "security", SECURITY_VIOLATION),
        (http.client.IncompleteRead(b"partial", 2), "invalid_response", INVALID_RESPONSE),
        (socket.timeout("timed out"), "timeout", TIMEOUT),
        (ConnectionResetError("connection reset"), "transport", NETWORK_ERROR),
    ],
)
def test_read_failure_preserves_exception_and_normalizes_kind(failure, kind, code):
    response = Mock()
    response.read.side_effect = failure

    with pytest.raises(SafeHTTPError) as caught:
        read_limited_response(response, max_bytes=16)

    response.read.assert_called_once_with(17)
    assert caught.value.__cause__ is failure
    assert caught.value.kind == kind
    normalized = ErrorParser("provider").parse(exception=caught.value)
    assert normalized is not None
    assert normalized.code == code


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        (b"", None),
        (b'{"error":"unavailable"}', '{"error":"unavailable"}'),
        (b"a" * 2049, "a" * 2048 + "... (truncated)"),
    ],
)
def test_http_status_error_captures_bounded_body(body, expected):
    error = http_status_error(io.BytesIO(body), 201, "60")
    assert (error.kind, error.status_code, error.response_body, error.retry_after_header) == (
        "http_status", 201, expected, "60",
    )


def test_http_status_error_preserves_size_limit_and_response_metadata():
    with pytest.raises(SafeHTTPError) as caught:
        http_status_error(io.BytesIO(b"a" * (MAX_RESPONSE_BYTES + 1)), 503, "120")

    error = caught.value
    assert (error.kind, error.status_code, error.response_body, error.retry_after_header) == (
        "response_too_large", 503, None, "120",
    )
    normalized = ErrorParser("provider").parse(exception=error)
    assert normalized is not None
    assert normalized.retry_after == 120.0


def test_model_requests_require_explicit_lan_ip_and_use_direct_transport(monkeypatch):
    from coding_agent.cli._providers import _fetch_models
    from coding_agent.core.config import AgentConfig, default_config_dict
    from coding_agent.core.providers.openai_compat import (
        ProviderEndpoint,
        post_chat_completion_result,
    )
    from coding_agent.core.router import ModelRouter

    host = "192.168.50.20"
    url = f"http://{host}:18080/v1"
    direct_open = Mock()
    monkeypatch.setattr("coding_agent.core.utils.safe_local_http._direct_opener.open", direct_open)

    with pytest.raises(ValueError, match="Endpoint-URL"):
        post_chat_completion_result(ProviderEndpoint("lan", url, "m"), "token", "s", "u")
    assert _fetch_models(url, "token", 5)[0] is None
    direct_open.assert_not_called()

    config_data = default_config_dict()
    config_data["agent"]["lan_allowlist"] = [host]
    config_data["nodes"] = {"lan": {"endpoint": url, "models": ["m"]}}
    config = AgentConfig.from_dict(config_data)
    router = ModelRouter.from_config(config)
    with io.BytesIO(b'{"choices":[{"message":{"content":"ok"}}]}') as reply:
        reply.status = 200
        reply.headers = {"Content-Type": "application/json"}
        direct_open.return_value = reply
        assert router.complete("coder", "s", "u").provider_used == "lan"
        assert direct_open.call_args.args[0].full_url == url + "/chat/completions"

    with io.BytesIO(b'{"data":[{"id":"m"}]}') as reply:
        direct_open.return_value = reply
        assert _fetch_models(url, "token", 5, lan_allowlist=config.lan_allowlist) == (["m"], None)
        assert direct_open.call_args.args[0].full_url == url + "/models"
