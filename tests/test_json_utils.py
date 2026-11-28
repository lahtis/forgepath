from coding_agent.core.json_utils import (
    extract_first_json_object,
    parse_edits_json,
    parse_plan_dict,
    parse_tool_action_dict,
)


def test_raw_json():
    edits = parse_edits_json('{"edits": [{"path": "a.py", "old_string": "x", "new_string": "y"}]}')
    assert edits is not None
    assert edits[0]["path"] == "a.py"


def test_fenced_json_prose():
    text = 'Tassa on muutos:\n```json\n{"edits": [{"path": "a.py", "old_string": "x", "new_string": "y"}]}\n```\nToivottavasti auttaa!'
    edits = parse_edits_json(text)
    assert edits is not None
    assert edits[0]["path"] == "a.py"


def test_fence_single_line_no_newline():
    # Fence without mandatory newline after opening marker
    text = '```json {"edits": [{"path": "a.py", "old_string": "x", "new_string": "y"}]}```'
    edits = parse_edits_json(text)
    assert edits is not None
    assert edits[0]["path"] == "a.py"


def test_first_brace_invalid_then_valid():
    # First balanced {...} is not valid JSON; valid object appears later
    text = 'Teksti {ei json} ja sitten {"edits": [{"path": "a.py", "old_string": "x", "new_string": "y"}]}'
    edits = parse_edits_json(text)
    assert edits is not None
    assert edits[0]["path"] == "a.py"


def test_unbalanced_first_brace_then_valid_object():
    # First '{' never forms a balanced object, but a later valid object exists
    text = 'prefix { "a": 1 {"edits":[{"path":"a.py","old_string":"x","new_string":"y"}]}'
    edits = parse_edits_json(text)
    assert edits is not None
    assert edits[0]["new_string"] == "y"


def test_brace_inside_string():
    text = '{"edits": [{"path": "a.py", "old_string": "a { } b", "new_string": "c"}]}'
    edits = parse_edits_json(text)
    assert edits is not None
    assert edits[0]["old_string"] == "a { } b"


def test_empty_old_string_allowed_as_prepend_anchor():
    edits = parse_edits_json('{"edits": [{"path": "a.py", "old_string": "", "new_string": "y\\n"}]}')
    assert edits is not None
    assert edits[0]["old_string"] == ""
    assert edits[0]["new_string"] == "y\n"


def test_empty_new_string_allowed():
    edits = parse_edits_json('{"edits": [{"path": "a.py", "old_string": "x", "new_string": ""}]}')
    assert edits is not None
    assert edits[0]["new_string"] == ""


def test_invalid_cases():
    assert parse_edits_json('ei jsonia ollenkaan') is None
    assert parse_edits_json('{"edits": "vaara tyyppi"}') is None
    assert parse_edits_json('{"edits": []}') is None
    assert parse_edits_json('{"edits": [{"path": "a.py"}]}') is None
    assert parse_edits_json('{"edits": [{"path": "a.py", "old_string": 123, "new_string": "y"}]}') is None
    assert parse_edits_json('{"edits": [{"path": "", "old_string": "x", "new_string": "y"}]}') is None


def test_broken_json_returns_none():
    assert parse_edits_json('{"edits": [{"path": "a.py", "old_string": "x"') is None


def test_plan_dict():
    text = '```json\n{"files_to_read": ["a.py"], "plan": "tee x"}\n```'
    plan = parse_plan_dict(text)
    assert plan is not None
    assert plan["files_to_read"] == ["a.py"]
    assert plan["plan"] == "tee x"


def test_tool_action_dict():
    assert parse_tool_action_dict('```json\n{"tool":"read_file","args":{"path":"a.py"}}\n```') == {
        "tool": "read_file",
        "args": {"path": "a.py"},
    }
    assert parse_tool_action_dict('prefix {"final":"done"} suffix') == {"final": "done"}
    assert parse_tool_action_dict('{"edits": []}') is None


def test_extract_first_json_object_skips_non_dict():
    # Valid JSON but not a dict at top-level candidate -> continue search
    text = '[1,2,3] {"ok": true}'
    assert extract_first_json_object(text) == {"ok": True}


def test_extract_first_json_object_recovers_after_decoder_limits():
    limit = sys.get_int_max_str_digits()
    if limit:
        oversized = '{"number":' + '1' * (limit + 1) + '}'
        assert extract_first_json_object(oversized + ' {"ok": true}') == {"ok": True}
    deeply_nested = '{"items":' + '[' * 10000 + '0' + ']' * 10000 + '}'
    assert extract_first_json_object(deeply_nested + ' {"ok": true}') == {"ok": True}
import sys
