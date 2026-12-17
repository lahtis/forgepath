from __future__ import annotations

import json
import sqlite3

import pytest

from forgepath.core.simulation_archive import archive_request


def _policy(cooldown: str = "max") -> dict:
    return {
        "schema_version": 1,
        "rule": [
            {"id": "quota", "code": "QUOTA", "when": {"status": 429}},
            {"id": "unavailable", "code": "RETRY", "when": {"status": 503}},
            {"id": "unseen", "code": "RETRY", "when": {"status": 504}},
        ],
        "policy": {
            "QUOTA": {"cooldown": cooldown, "temporary": True},
            "RETRY": {"cooldown": "none"},
            "UNKNOWN_ERROR": {"cooldown": "none"},
        },
        "fallback": {"code": "UNKNOWN_ERROR"},
    }


def test_archive_replays_order_and_compares_candidate_after_restart(tmp_path):
    path = tmp_path / "history.sqlite"
    assert archive_request({"action": "list"}, path=path) == {"runs": []}
    assert not path.exists()
    record = archive_request({
        "action": "record", "label": "Policy test", "rules": _policy(), "version": "v1",
        "events": [
            {"input": {"status": 429, "provider": "a"}, "expected": {"cooldown": "max"}},
            {"input": {"status": 503, "provider": "b"}, "expected": {"code": "RETRY"}},
            {"input": {"status": 418, "provider": "c"}},
        ],
    }, path=path)

    id_ = record["id"]
    replay = archive_request({"action": "replay", "id": id_}, path=path)
    assert replay["matches_recording"]
    assert [step["actual"]["rule_id"] for step in replay["baseline"]["steps"]] == [
        "quota", "unavailable", None,
    ]
    assert replay["baseline"]["summary"] == {
        "events": 3, "passed": 2, "failed": 0, "unknown": 1, "untested_rules": ["unseen"],
    }
    compared = archive_request({
        "action": "compare", "id": id_, "rules": _policy("none"), "version": "v2",
    }, path=path)
    assert compared["matches_recording"]
    assert compared["baseline"]["policy"]["version"] == "v1"
    assert compared["candidate"]["policy"]["version"] == "v2"
    assert compared["baseline"]["policy"]["sha256"] != compared["candidate"]["policy"]["sha256"]
    assert compared["changed_sections"] == ["policy"]
    assert [change["index"] for change in compared["changes"]] == [1]
    assert compared["changes"][0]["candidate"]["cooldown"] == "none"
    assert compared["candidate"]["summary"]["failed"] == 1
    assert archive_request({"action": "replay", "id": id_}, path=path) == replay
    assert archive_request({"action": "list"}, path=path)["runs"][0]["id"] == id_
    assert archive_request({"action": "list", "before": id_}, path=path) == {"runs": []}


def test_archive_redacts_inputs_and_rejects_sensitive_rules(tmp_path, monkeypatch):
    path = tmp_path / "history.sqlite"
    secret = "my-long-secret-for-forgepath"
    monkeypatch.setenv("FORGEPATH_TEST_TOKEN", secret)
    rules = _policy()
    rules["rule"][0]["when"]["fields"] = [
        {"source": "body", "path": ["error", "reason"], "op": "eq", "value": "quota"},
    ]
    record = archive_request({
        "action": "record", "rules": rules,
        "events": [{
            "input": {
                "status": 429, "text": f"Bearer {secret}",
                "body": {"error": {"reason": "quota"}, "access_token": secret},
                "headers": {"authorization": secret},
                "request": {"body": "request content must not be persisted"},
            },
        }],
    }, path=path)
    step = record["steps"][0]
    assert step["redacted"]
    assert step["actual"]["code"] == "QUOTA"
    assert step["input"]["body"]["error"]["reason"] == "quota"
    assert "request" not in step["input"]
    with sqlite3.connect(path) as db:
        raw = db.execute("SELECT payload FROM simulation_runs").fetchone()[0]
    assert secret not in raw
    assert "request content" not in raw
    assert json.loads(raw)["events"][0]["input"]["headers"]["authorization"] == "[REDACTED]"
    rules["rule"][0]["when"]["fields"] = [
        {"source": "headers", "path": ["authorization"], "op": "eq", "value": "credential"},
    ]
    with pytest.raises(ValueError, match="matching sensitive fields"):
        archive_request({
            "action": "record", "rules": rules, "events": [{"input": {"status": 429}}],
        }, path=path)
    assert len(archive_request({"action": "list"}, path=path)["runs"]) == 1


def test_archive_rejects_invalid_sequence_without_writing(tmp_path):
    path = tmp_path / "history.sqlite"
    with pytest.raises(ValueError, match="Each event needs an input"):
        archive_request({
            "action": "record", "rules": _policy(),
            "events": [{"input": {"status": 429}}, {"bad": True}],
        }, path=path)
    assert not path.exists()
