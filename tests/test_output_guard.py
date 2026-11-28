import pytest

from coding_agent.core.output_guard import guard_output


def test_guard_empty_response():
    r = guard_output("", role="coder", expected="text")
    assert not r.ok and r.error_type == "empty_response"


def test_guard_truncated_finish_reason():
    r = guard_output('{"edits":[{"path":"a.py"', role="coder", expected="edit_json", finish_reason="length")
    assert not r.ok and r.error_type == "truncated"


def test_guard_refusal_text():
    r = guard_output("I'm sorry, I cannot help with that.", role="coder", expected="text")
    assert not r.ok and r.error_type == "refusal"


def test_guard_invalid_json():
    r = guard_output("not json", role="coder", expected="json")
    assert not r.ok and r.error_type == "invalid_json"
    assert r.failure_class == "json_decode_error"


def test_guard_handles_json_decoder_limits():
    text = '[' * 10000 + '0' + ']' * 10000
    result = guard_output(text, expected="json")
    assert not result.ok
    assert result.failure_class == "json_decode_error"


def test_guard_requires_an_object_for_required_keys():
    result = guard_output("[1, 2]", expected="json", schema={"required": ["plan"]})
    assert not result.ok
    assert result.error_type == "schema_error"
    assert guard_output("[1, 2]", expected="json").ok


def test_guard_edit_json_missing_edits():
    r = guard_output('{"foo": 1}', role="coder", expected="edit_json")
    assert not r.ok and r.error_type == "schema_error"
    assert r.failure_class == "missing_edits"


def test_guard_edit_json_empty_edits():
    r = guard_output('{"edits": []}', role="coder", expected="edit_json")
    assert not r.ok and r.error_type == "empty_result"


def test_guard_valid_edit_json():
    r = guard_output('{"edits":[{"path":"a.py","old_string":"a","new_string":"b"}]}', role="coder", expected="edit_json")
    assert r.ok


def test_guard_valid_edit_json_with_fence():
    r = guard_output('```json\n{"edits":[{"path":"a.py","old_string":"a","new_string":"b"}]}\n```', role="coder", expected="edit_json")
    assert r.ok


def test_guard_schema_required_key():
    r = guard_output('{"plan":"x"}', role="planner", expected="json", schema={"required": ["files_to_read", "plan"]})
    assert not r.ok and r.error_type == "schema_error"


def test_guard_too_short():
    r = guard_output("ok", role="coder", expected="text", min_length=20)
    assert not r.ok and r.error_type == "too_short"


def test_router_guard_failure_sets_validation_exhausted(monkeypatch):
    from coding_agent.core.providers.openai_compat import ProviderEndpoint
    from coding_agent.core.router import ModelRouter, Needs

    ep = ProviderEndpoint("p1", "http://a/v1", "m1")
    router = ModelRouter({"coder": [ep]}, cooldown_seconds=60)

    monkeypatch.setattr(
        "coding_agent.core.router.post_chat_completion",
        lambda *a, **k: "not json",
    )

    with pytest.raises(RuntimeError) as ei:
        router.complete_messages(
            "coder",
            [{"role": "user", "content": "return json"}],
            needs=Needs(json_output=True),
            output_kind="json",
        )
    assert bool(getattr(ei.value, "validation_exhausted", False)) is True
