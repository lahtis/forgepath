from forgepath.core.redaction import (
    is_sensitive_key,
    redact_mapping,
    redact_value,
    scrub_secret_text,
)


def test_is_sensitive_key_detects_common_secrets_and_data_keys():
    assert is_sensitive_key("api_key")
    assert is_sensitive_key("Authorization")
    assert is_sensitive_key("response_body")
    assert is_sensitive_key("old_string")
    assert not is_sensitive_key("input_tokens")
    assert not is_sensitive_key("api_key_env")
    assert not is_sensitive_key("max_tool_schema_tokens")


def test_redact_value_summarizes_and_scrubs():
    assert redact_value("api_key", "secret123") == "[REDACTED len=9]"
    assert redact_value("path", "a.txt") == "a.txt"
    long = "x" * 200
    red = redact_value("command", long)
    assert red.startswith("x" * 80)
    assert "chars)" in red
    scrubbed = redact_value("note", "Bearer sk-12345678901234567890")
    assert "sk-12345678901234567890" not in scrubbed
    assert "[REDACTED]" in scrubbed


def test_redact_mapping_redacts_sensitive_keys_and_extra_body():
    obj = {
        "api_key": "secret",
        "nested": {"password": "pw", "ok": 1},
        "extra_body": {"vendor_flag": "value", "nested": {"x": 1}},
        "tokens": {"input_tokens": 1, "output_tokens": 2, "total_tokens": 3},
    }
    red = redact_mapping(obj)
    assert red["api_key"] == "[REDACTED]"
    assert red["nested"]["password"] == "[REDACTED]"
    assert red["nested"]["ok"] == 1
    assert red["extra_body"]["vendor_flag"] == "[REDACTED]"
    assert red["extra_body"]["nested"] == {"x": "[REDACTED]"}
    assert red["tokens"] == {"input_tokens": 1, "output_tokens": 2, "total_tokens": 3}


def test_redact_mapping_redacts_invalid_token_shape():
    red = redact_mapping({"tokens": {"input_tokens": "credential", "output_tokens": None, "total_tokens": None}})
    assert red["tokens"] == "[REDACTED]"


def test_scrub_secret_text_env_and_patterns(monkeypatch):
    from forgepath.core.redaction import clear_redaction_caches

    clear_redaction_caches()
    monkeypatch.setenv("MY_SECRET_TOKEN", "env-secret-value")
    text = "token=env-secret-value and sk-12345678901234567890"
    out = scrub_secret_text(text)
    assert "env-secret-value" not in out
    assert "sk-12345678901234567890" not in out
    assert "[REDACTED_SECRET]" in out or "[REDACTED]" in out


def test_error_parser_scrubs_secrets_in_details_and_message():
    from forgepath.core.errors import ErrorParser

    parser = ErrorParser(provider="openai")
    err = parser.parse(
        {
            "error": {
                "message": "bad key sk-12345678901234567890",
                "type": "invalid_request_error",
                "code": "invalid_api_key",
            }
        },
        http_status=401,
    )
    assert err is not None
    assert "sk-12345678901234567890" not in (err.message or "")
    details = dict(err.details or {})
    blob = str(details)
    assert "sk-12345678901234567890" not in blob


def test_safe_http_error_scrubs_message_and_hides_body_in_repr():
    from forgepath.core.utils.safe_http_common import SafeHTTPError

    exc = SafeHTTPError(
        "Bearer sk-12345678901234567890 failed",
        kind="http_status",
        status_code=401,
        response_body='{"error":"sk-12345678901234567890"}',
    )
    assert "sk-12345678901234567890" not in str(exc)
    r = repr(exc)
    assert "sk-12345678901234567890" not in r
    assert "response_body_len" in r
    # raw body kept for parser use
    assert exc.response_body is not None


def test_audit_record_redacts_details(monkeypatch, tmp_path):
    from forgepath.core.audit import AuditEvent, AuditLog

    log = AuditLog(tmp_path / "audit.jsonl")
    log.record(
        AuditEvent(
            timestamp="2026-01-01T00:00:00Z",
            request_id="r1",
            event_type="tool_call",
            tool="run_shell",
            args_summary="command='curl -H Authorization: Bearer sk-12345678901234567890'",
            outcome="error",
            details={"error": "Bearer sk-12345678901234567890", "token": "abc123secretvalue"},
        )
    )
    data = (tmp_path / "audit.jsonl").read_text(encoding="utf-8")
    assert "sk-12345678901234567890" not in data
    assert "abc123secretvalue" not in data


def test_trace_emit_scrubs_secret_strings(monkeypatch, tmp_path):
    from forgepath.core import observability

    trace_file = tmp_path / "trace.jsonl"
    monkeypatch.setenv("FORGEPATH_TRACE_FILE", str(trace_file))
    observability.record_event("test", detail="Bearer sk-12345678901234567890", ok=True)
    data = trace_file.read_text(encoding="utf-8")
    assert "sk-12345678901234567890" not in data
    assert "[REDACTED]" in data or "REDACTED_SECRET" in data


def test_redaction_allow_deny_matrix():
    from forgepath.core.redaction import redact_mapping

    obj = {
        "api_key": "secret",
        "authorization": "Bearer abc",
        "response_body": '{"token":"x"}',
        "password": "pw",
        "api_key_env": "OPENAI_API_KEY",
        "input_tokens": 12,
        "output_tokens": 3,
        "total_tokens": 15,
        "max_tool_schema_tokens": 8000,
        "model": "gpt-x",
        "detail": "ok",
    }
    red = redact_mapping(obj, redact_secrets_in_strings=True)
    # deny/leakage
    assert red["api_key"] == "[REDACTED]"
    assert red["authorization"] == "[REDACTED]"
    assert red["response_body"] == "[REDACTED]"
    assert red["password"] == "[REDACTED]"
    # allow
    assert red["api_key_env"] == "OPENAI_API_KEY"
    assert red["input_tokens"] == 12
    assert red["output_tokens"] == 3
    assert red["total_tokens"] == 15
    assert red["max_tool_schema_tokens"] == 8000
    assert red["model"] == "gpt-x"


def test_cli_json_event_scrubs(monkeypatch, capsys):
    from forgepath.cli._helpers import emit_json_event
    from forgepath.core.engine import AgentEvent

    emit_json_event(AgentEvent("error", "bad sk-12345678901234567890", "body sk-12345678901234567890"))
    out = capsys.readouterr().out
    assert "sk-12345678901234567890" not in out
    assert "[REDACTED]" in out


def test_logging_filter_scrubs_exc_info(capsys):
    import logging

    from forgepath.cli._helpers import _RedactingFilter

    logger = logging.getLogger("test.redaction.exc")
    logger.handlers[:] = []
    logger.propagate = False
    logger.setLevel(logging.INFO)
    h = logging.StreamHandler()
    h.addFilter(_RedactingFilter())
    logger.addHandler(h)
    try:
        raise RuntimeError("Bearer sk-12345678901234567890")
    except RuntimeError:
        logger.exception("boom")
    err = capsys.readouterr().err
    assert "sk-12345678901234567890" not in err
