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
    monkeypatch.setenv("MY_SECRET_TOKEN", "env-secret-value")
    text = "token=env-secret-value and sk-12345678901234567890"
    out = scrub_secret_text(text)
    assert "env-secret-value" not in out
    assert "sk-12345678901234567890" not in out
    assert "[REDACTED_SECRET]" in out or "[REDACTED]" in out
