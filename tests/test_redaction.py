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


SECRET = "sk-12345678901234567890"
BEARER = "Bearer sk-12345678901234567890"


def _assert_no_secret(text: str):
    assert SECRET not in str(text)
    assert "Authorization: Bearer" not in str(text) or "[REDACTED]" in str(text)


def test_allow_deny_audit_channel(tmp_path):
    from forgepath.core.audit import AuditEvent, AuditLog

    log = AuditLog(tmp_path / "audit.jsonl")
    log.record(AuditEvent(
        timestamp="2026-01-01T00:00:00Z",
        request_id="r1",
        event_type="tool_call",
        tool="run_shell",
        args_summary=f"command='curl -H {BEARER}'",
        outcome="error",
        details={
            "error": BEARER,
            "api_key": SECRET,
            "response_body": f'{{"token":"{SECRET}"}}',
            "safe": "ok",
            "input_tokens": 10,
        },
    ))
    data = (tmp_path / "audit.jsonl").read_text(encoding="utf-8")
    _assert_no_secret(data)
    assert '"safe": "ok"' in data or "'safe': 'ok'" in data or "ok" in data


def test_allow_deny_trace_channel(tmp_path, monkeypatch):
    from forgepath.core import observability

    trace_file = tmp_path / "trace.jsonl"
    monkeypatch.setenv("FORGEPATH_TRACE_FILE", str(trace_file))
    observability.record_event(
        "provider_error",
        error=BEARER,
        response_body=f'{{"k":"{SECRET}"}}',
        authorization=BEARER,
        provider="p",
        input_tokens=5,
        api_key_env="OPENAI_API_KEY",
    )
    data = trace_file.read_text(encoding="utf-8")
    _assert_no_secret(data)
    assert "OPENAI_API_KEY" in data
    assert '"input_tokens": 5' in data


def test_allow_deny_cli_channel(capsys):
    from forgepath.cli._helpers import emit_json_event, eprint
    from forgepath.core.engine import AgentEvent

    eprint(f"oops {BEARER}")
    emit_json_event(AgentEvent("error", f"msg {SECRET}", f"data {SECRET}"))
    out = capsys.readouterr()
    _assert_no_secret(out.err)
    _assert_no_secret(out.out)


def test_allow_deny_error_parser_channel():
    from forgepath.core.errors import ErrorParser

    parser = ErrorParser(provider="openai")
    err = parser.parse(
        {"error": {"message": f"bad {SECRET}", "type": "invalid_request_error", "code": "invalid_api_key"}},
        http_status=401,
    )
    assert err is not None
    _assert_no_secret(err.message or "")
    _assert_no_secret(str(err.details))


def test_allow_deny_safe_http_error_channel():
    from forgepath.core.utils.safe_http_common import SafeHTTPError

    exc = SafeHTTPError(f"fail {BEARER}", kind="http_status", status_code=401, response_body=SECRET)
    _assert_no_secret(str(exc))
    _assert_no_secret(repr(exc))
    assert exc.response_body == SECRET  # raw kept for parser, not for display


def test_allow_deny_config_masked_channel():
    from forgepath.core.config import AgentConfig, default_config_dict, masked_config_dict

    data = default_config_dict()
    data.setdefault("providers", {}).setdefault("ollama-local", {})["extra_body"] = {"api_key": SECRET, "safe": "x"}
    cfg = AgentConfig.from_dict(data)
    masked = masked_config_dict(cfg)
    blob = str(masked)
    _assert_no_secret(blob)
    assert "OPENAI_API_KEY" not in blob  # not present; just sanity
    assert masked["providers"]["ollama-local"]["extra_body"]["safe"] == "[REDACTED]" or "REDACTED" in str(masked["providers"]["ollama-local"]["extra_body"])


def test_allow_deny_logging_channel(capsys):
    import logging

    from forgepath.cli._helpers import _RedactingFilter

    logger = logging.getLogger("test.redaction.matrix")
    logger.handlers[:] = []
    logger.propagate = False
    logger.setLevel(logging.INFO)
    h = logging.StreamHandler()
    h.addFilter(_RedactingFilter())
    logger.addHandler(h)
    logger.info("token=%s", SECRET)
    try:
        raise RuntimeError(BEARER)
    except RuntimeError:
        logger.exception("failed")
    err = capsys.readouterr().err
    _assert_no_secret(err)


def test_redaction_guard_known_sinks_use_redaction():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1] / "src" / "forgepath"
    audit = (root / "core" / "audit.py").read_text(encoding="utf-8")
    obs = (root / "core" / "observability.py").read_text(encoding="utf-8")
    cli = (root / "cli" / "_helpers.py").read_text(encoding="utf-8")
    parser = (root / "core" / "errors" / "parser.py").read_text(encoding="utf-8")
    assert "redact_mapping" in audit
    assert "scrub_secret_text" in audit
    assert "_redact" in obs and "scrub_secret_text" in obs
    assert "scrub_cli_text" in cli
    assert "emit_json_event" in cli
    assert "scrub_secret_text" in parser


def test_redaction_guard_no_new_raw_jsonl_sinks():
    """Guard: new code writing JSONL/trace/audit lines should use known redacted sinks."""
    from pathlib import Path

    root = Path(__file__).resolve().parents[1] / "src" / "forgepath"
    allowed = {
        "core/audit.py",
        "core/observability.py",
    }
    offenders = []
    for p in root.rglob("*.py"):
        rel = p.relative_to(root).as_posix()
        if rel in allowed:
            continue
        text = p.read_text(encoding="utf-8")
        # Heuristic: direct jsonl append writes are sensitive; require review/allowlist.
        if 'open(' in text and '.jsonl' in text and ('"a"' in text or "'a'" in text) and "json.dumps" in text:
            offenders.append(rel)
    assert offenders == [], f"New raw JSONL sinks found; add redaction or allowlist: {offenders}"


def test_allow_deny_tool_arg_summarization():
    from forgepath.core.audit import summarize_args

    args = {
        "api_key": SECRET,
        "token": SECRET,
        "password": SECRET,
        "authorization": BEARER,
        "path": "safe.txt",
        "timeout": 30,
        "command": f"echo {SECRET}",
    }
    summary = summarize_args(args, tool_name="run_shell")
    _assert_no_secret(summary)
    assert "safe.txt" in summary or "path" in summary


def test_allow_deny_tool_registry_audit(tmp_path):
    from forgepath.core.audit import AuditLog
    from forgepath.core.tools.registry import ToolRegistry

    reg = ToolRegistry(repo_path=tmp_path, audit_log=AuditLog(tmp_path / "audit.jsonl"))

    def leaky(secret: str) -> str:
        raise RuntimeError(f"boom {secret}")

    reg.register_func(leaky, name="leaky", description="test")
    try:
        reg.execute("leaky", {"secret": SECRET})
    except RuntimeError:
        pass
    data = (tmp_path / "audit.jsonl").read_text(encoding="utf-8")
    _assert_no_secret(data)


def test_redaction_guard_cli_stderr_uses_eprint():
    """Guard: CLI modules should route stderr text through eprint/scrubbing."""
    from pathlib import Path

    root = Path(__file__).resolve().parents[1] / "src" / "forgepath" / "cli"
    allowed = {"_helpers.py"}
    offenders = []
    for p in root.glob("*.py"):
        if p.name in allowed:
            continue
        text = p.read_text(encoding="utf-8")
        if 'file=sys.stderr' in text:
            offenders.append(p.name)
    assert offenders == [], f"CLI stderr output bypasses redaction helper: {sorted(set(offenders))}"


def test_redaction_guard_stderr_allowlist_in_src():
    """Guard: raw stderr prints only in known-safe locations; others must be reviewed."""
    from pathlib import Path

    root = Path(__file__).resolve().parents[1] / "src" / "forgepath"
    allowed = {
        "cli/_helpers.py",  # eprint implementation
        "core/observability.py",  # emits already-redacted trace lines
        "core/config.py",  # scrubbed warning prints
        "core/engine.py",  # scrubbed interactive diff preview / prompts
    }
    offenders = []
    for p in root.rglob("*.py"):
        rel = p.relative_to(root).as_posix()
        if rel in allowed:
            continue
        if "file=sys.stderr" in p.read_text(encoding="utf-8"):
            offenders.append(rel)
    assert offenders == [], f"Raw stderr prints outside allowlist; add scrubbing or allowlist: {sorted(offenders)}"


def test_redaction_guard_cli_stdout_json_uses_print_json():
    """Guard: CLI JSON stdout should go through print_json/scrubbed helper."""
    from pathlib import Path

    root = Path(__file__).resolve().parents[1] / "src" / "forgepath" / "cli"
    allowed = {"_helpers.py"}
    offenders = []
    for p in root.glob("*.py"):
        if p.name in allowed:
            continue
        text = p.read_text(encoding="utf-8")
        if "print(json.dumps(" in text:
            offenders.append(p.name)
    assert offenders == [], f"CLI JSON stdout bypasses print_json scrub: {sorted(set(offenders))}"


def test_redaction_guard_model_prompt_paths_go_through_router():
    """Guard: direct provider chat calls are restricted to router/provider implementation."""
    from pathlib import Path

    root = Path(__file__).resolve().parents[1] / "src" / "forgepath"
    allowed = {
        "core/router.py",
        "core/providers/openai_compat.py",
    }
    offenders = []
    for p in root.rglob("*.py"):
        rel = p.relative_to(root).as_posix()
        if rel in allowed:
            continue
        text = p.read_text(encoding="utf-8")
        if "post_chat_completion(" in text or "post_chat_completion_result(" in text:
            offenders.append(rel)
    assert offenders == [], (
        "Direct provider chat calls outside router/provider boundary; "
        f"use ModelRouter.complete_messages or add reviewed allowlist: {sorted(offenders)}"
    )


def test_allow_deny_tool_args_all_sensitive_keys_scrubbed():
    from forgepath.core.audit import summarize_args

    sensitive = {
        "api_key": SECRET,
        "apikey": SECRET,
        "token": SECRET,
        "access_token": SECRET,
        "refresh_token": SECRET,
        "password": SECRET,
        "secret": SECRET,
        "authorization": BEARER,
        "cookie": f"session={SECRET}",
        "session": SECRET,
        "credential": SECRET,
        "private_key": SECRET,
    }
    summary = summarize_args(sensitive, tool_name="any_tool")
    _assert_no_secret(summary)
    for k in sensitive:
        assert k in summary  # key names kept

    safe = {"api_key_env": "OPENAI_API_KEY", "path": "x.py", "timeout": 10, "max_tokens": 100}
    summary2 = summarize_args(safe)
    assert "OPENAI_API_KEY" in summary2
    assert "x.py" in summary2
    assert "10" in summary2


def test_allow_deny_observability_llm_io_scrubs(tmp_path, monkeypatch):
    from forgepath.core import observability

    sink = tmp_path / "llm.jsonl"
    monkeypatch.setenv("FORGEPATH_LLM_IO_FILE", str(sink))
    observability.record_llm_io(
        phase="request",
        api_key=SECRET,
        messages=[{"role": "user", "content": f"use {BEARER}"}],
        response={"token": SECRET, "ok": True},
    )
    data = sink.read_text(encoding="utf-8")
    _assert_no_secret(data)


def test_allow_deny_provider_error_body_scrubbed():
    from forgepath.core.errors import ErrorParser

    parser = ErrorParser(provider="openai")
    err = parser.parse(
        {"error": {"message": f"bad {SECRET}", "metadata": {"leaked": BEARER}, "code": "invalid_api_key"}},
        http_status=401,
    )
    assert err is not None
    blob = str(err.details) + str(err.message)
    _assert_no_secret(blob)


def test_allow_deny_trace_exception_message_scrubbed(tmp_path, monkeypatch):
    from forgepath.core import observability

    trace_file = tmp_path / "trace.jsonl"
    monkeypatch.setenv("FORGEPATH_TRACE_FILE", str(trace_file))
    observability.record_event("error", exception_message=f"fail {SECRET}", detail=BEARER)
    data = trace_file.read_text(encoding="utf-8")
    _assert_no_secret(data)


def test_logging_filter_covers_non_propagating_logger(capsys):
    import logging

    from forgepath.cli._helpers import _install_redacting_filter

    _install_redacting_filter()
    logger = logging.getLogger("test.redaction.nonprop")
    logger.handlers[:] = []
    logger.propagate = False
    logger.setLevel(logging.INFO)
    h = logging.StreamHandler()
    logger.addHandler(h)  # should get redaction filter via monkeypatch
    logger.info("token=%s", SECRET)
    err = capsys.readouterr().err
    _assert_no_secret(err)


def test_allow_deny_tool_arg_matrix_common_tools():
    from forgepath.core.audit import summarize_args

    cases = [
        ("run_shell", {"command": f"curl -H 'Authorization: Bearer {SECRET}'", "cwd": "/tmp"}),
        ("write_file", {"path": "a.txt", "content": f"api_key={SECRET}"}),
        ("edit_file", {"path": "a.txt", "old_string": f"token={SECRET}", "new_string": "safe"}),
        ("web_fetch", {"url": "https://example.com", "headers": {"Authorization": f"Bearer {SECRET}"}}),
        ("http_request", {"url": "https://example.com", "api_key": SECRET}),
        ("git_show", {"ref": "HEAD", "token": SECRET}),
        ("python_pyright", {"path": "src", "extra_env": {"API_KEY": SECRET}}),
    ]
    for tool, args in cases:
        summary = summarize_args(args, tool_name=tool)
        _assert_no_secret(summary)

    # allow-list sanity for common safe fields (non-tool-specific summary path)
    summary = summarize_args({"path": "a.py", "timeout": 30, "max_tokens": 200, "api_key_env": "OPENAI_API_KEY"}, tool_name="unknown_tool")
    assert "a.py" in summary
    assert "OPENAI_API_KEY" in summary
    assert "30" in summary


def test_role_context_build_messages_scrubs_secrets():
    from forgepath.core.roles import Role, RoleContext, SharedContext

    shared = SharedContext(
        task=f"fix {SECRET}",
        repo_map="map",
        repo_evidence=f"evidence {BEARER}",
        file_context=f"content {SECRET}",
        plan="plan",
        diff=f"diff {SECRET}",
    )
    for role in [Role.PLANNER, Role.CODER, Role.REVIEWER, Role.SECURITY, Role.TESTER]:
        ctx = RoleContext(role=role, system_prompt="sys")
        msgs = ctx.build_messages(shared)
        blob = str(msgs)
        _assert_no_secret(blob)


def test_router_scrub_messages_for_model_redacts_strings():
    from forgepath.core.router import ModelRouter

    messages = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": f"secret {SECRET} {BEARER}"},
        {"role": "assistant", "content": [{"type": "text", "text": f"leak {SECRET}"}]},
    ]
    scrubbed = ModelRouter._scrub_messages_for_model(messages)
    blob = str(scrubbed)
    _assert_no_secret(blob)
    assert scrubbed[0]["content"] == "sys"


def test_logging_redacting_filter_cannot_be_removed():
    import logging

    from forgepath.cli._helpers import _install_redacting_filter, _RedactingFilter

    _install_redacting_filter()
    root = logging.getLogger()
    before = [x for x in root.filters if isinstance(x, _RedactingFilter)]
    assert before
    for f in list(before):
        root.removeFilter(f)
    after = [x for x in root.filters if isinstance(x, _RedactingFilter)]
    assert after  # removal ignored for _RedactingFilter

    h = logging.StreamHandler()
    h.addFilter(_RedactingFilter())
    for f in list(h.filters):
        if isinstance(f, _RedactingFilter):
            h.removeFilter(f)
    assert any(isinstance(x, _RedactingFilter) for x in h.filters)


def test_allow_deny_all_builtin_tools_scrub_sensitive_args(tmp_path):
    from forgepath.core.audit import summarize_args
    from forgepath.core.tools.builtin import create_builtin_tools

    reg = create_builtin_tools(repo_path=tmp_path)
    tool_names = sorted(reg._tools.keys())
    assert tool_names  # sanity
    sensitive_args = {
        "api_key": SECRET,
        "token": SECRET,
        "authorization": BEARER,
        "password": SECRET,
        "secret": SECRET,
        "content": f"bearer {SECRET}",
    }
    for name in tool_names:
        summary = summarize_args(dict(sensitive_args), tool_name=name)
        _assert_no_secret(summary)


def test_redaction_guard_no_print_in_core_outside_allowlist():
    """Guard: core modules should not add raw print() calls outside reviewed allowlist."""
    import re
    from pathlib import Path

    root = Path(__file__).resolve().parents[1] / "src" / "forgepath" / "core"
    allowed = {
        "config.py",          # scrubbed stderr warnings
        "engine.py",          # scrubbed interactive diff preview/prompt
        "observability.py",   # redacted trace fallback to stderr
    }
    offenders = []
    for p in root.rglob("*.py"):
        rel = p.relative_to(root).as_posix()
        if rel in allowed:
            continue
        if re.search(r"\bprint\s*\(", p.read_text(encoding="utf-8")):
            offenders.append(rel)
    assert offenders == [], f"Raw print() in core outside allowlist: {sorted(offenders)}"
