"""Shared local archive for ordered, normalized Blueprint simulation inputs."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .error_profile import FIELD_SOURCES
from .error_rules import evaluate_error_rules, validate_error_rules
from .redaction import is_sensitive_key, redact_mapping, scrub_secret_text

MAX_EVENTS = 100
MAX_RECORD_BYTES = 1024 * 1024
OUTCOME_FIELDS = ("rule_id", "code", "cooldown")
_POLICY_FIELDS = ("cooldown", "temporary", "retry_after", "node_breaker", "failure_class")


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _redact_policy(value: Any) -> Any:
    # Preserve classification keys such as AUTH_FAILED and predicate field names.
    if isinstance(value, dict):
        return {scrub_secret_text(key): _redact_policy(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_redact_policy(item) for item in value]
    return scrub_secret_text(value) if isinstance(value, str) else value


def _snapshot(rules: Any, version: Any) -> dict[str, Any]:
    validate_error_rules(rules)
    if version is not None and not isinstance(version, str):
        raise ValueError("Policy version must be a string")
    policy = {
        "schema_version": rules["schema_version"],
        "rule": [
            {key: rule[key] for key in ("id", "code", "provider", "when") if key in rule}
            for rule in rules["rule"]
        ],
        "policy": {
            code: {key: fields[key] for key in _POLICY_FIELDS if key in fields}
            for code, fields in rules["policy"].items()
            if isinstance(fields, dict)
        },
        "fallback": {key: rules["fallback"][key] for key in ("code",) if key in rules.get("fallback", {})},
    }
    # Keep only parser metadata and fields read by the offline evaluator.
    if isinstance(rules.get("parse"), dict):
        policy["parse"] = rules["parse"]
    for rule in policy["rule"]:
        for predicate in rule["when"].get("fields", []):
            path = predicate.get("path", [])
            if any(is_sensitive_key(segment) for segment in path if isinstance(segment, str)):
                raise ValueError("A policy matching sensitive fields cannot be archived")
    if _redact_policy(policy) != policy:
        raise ValueError("Remove sensitive values from the policy before archiving or comparing it")
    payload = _json(policy)
    if len(payload.encode("utf-8")) > MAX_RECORD_BYTES:
        raise ValueError("Policy is too large to archive")
    return {
        "version": scrub_secret_text(version) if version else None,
        "sha256": hashlib.sha256(payload.encode()).hexdigest(),
        "rules": policy,
    }


def _events(raw: Any) -> list[dict[str, Any]]:
    if not isinstance(raw, list) or not 1 <= len(raw) <= MAX_EVENTS:
        raise ValueError(f"Expected between 1 and {MAX_EVENTS} events")
    events = []
    for event in raw:
        if not isinstance(event, dict) or not isinstance(event.get("input"), dict):
            raise ValueError("Each event needs an input object")
        expected = event.get("expected")
        if expected is not None and (
            not isinstance(expected, dict) or not expected or any(
                key not in OUTCOME_FIELDS or (value is not None and not isinstance(value, str))
                for key, value in expected.items()
            )
        ):
            raise ValueError("Expected rule_id, code or cooldown strings or null")
        model = event.get("model")
        if model is not None and not isinstance(model, str):
            raise ValueError("Model must be a string")
        cleaned = {
            key: redact_mapping(
                value, max_depth=16, max_list=100, max_str=4000,
                redact_secrets_in_strings=True,
            )
            for key, value in event["input"].items()
            if key in FIELD_SOURCES and key != "request"
        }
        cleaned = _redact_policy(cleaned)
        expected_clean = _redact_policy(expected)
        redacted = cleaned != event["input"] or expected_clean != expected
        if model and "model" not in cleaned:
            cleaned["model"] = scrub_secret_text(model)
            redacted = redacted or cleaned["model"] != model
        events.append({
            "input": cleaned, "expected": expected_clean, "redacted": redacted,
        })
    return events


def _run(snapshot: dict[str, Any], events: list[dict[str, Any]]) -> dict[str, Any]:
    rules = snapshot["rules"]
    steps = []
    for index, event in enumerate(events, 1):
        actual = evaluate_error_rules(rules, event["input"])
        expected = event["expected"]
        passed = None if expected is None else all(actual[key] == value for key, value in expected.items())
        steps.append({
            "index": index,
            **event,
            "actual": actual,
            "policy": rules["policy"].get(actual["code"]),
            "passed": passed,
        })
    matched = {step["actual"]["rule_id"] for step in steps}
    return {
        "policy": {key: snapshot[key] for key in ("version", "sha256")},
        "steps": steps,
        "summary": {
            "events": len(steps),
            "unknown": sum(step["actual"]["code"] in (None, "UNKNOWN_ERROR") for step in steps),
            "passed": sum(step["passed"] is True for step in steps),
            "failed": sum(step["passed"] is False for step in steps),
            "untested_rules": [rule["id"] for rule in rules["rule"] if rule["id"] not in matched],
        },
    }


def archive_path() -> Path:
    base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    return base / "forgepath" / "simulation-archive.sqlite"


def _connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    # Create privately even if the caller's umask allows shared files.
    os.close(os.open(path, os.O_CREAT | os.O_WRONLY, 0o600))
    return sqlite3.connect(path, timeout=5)


def _setup(conn: sqlite3.Connection) -> None:
    conn.execute(
        """CREATE TABLE IF NOT EXISTS simulation_runs (
            id INTEGER PRIMARY KEY,
            created TEXT NOT NULL,
            label TEXT NOT NULL,
            payload TEXT NOT NULL
        )"""
    )


def archive_request(request: Any, *, path: Path | None = None) -> dict[str, Any]:
    if not isinstance(request, dict):
        raise ValueError("Expected an archive request object")
    action = request.get("action")
    path = path if path is not None else archive_path()
    if action == "record":
        label = request.get("label") or "Blueprint"
        if not isinstance(label, str):
            raise ValueError("Label must be a string")
        snapshot = _snapshot(request.get("rules"), request.get("version"))
        events = _events(request.get("events"))
        run = _run(snapshot, events)
        payload = _json({"snapshot": snapshot, "events": events, "run": run})
        if len(payload.encode("utf-8")) > MAX_RECORD_BYTES:
            raise ValueError("Simulation record is too large")
        created = datetime.now(timezone.utc).isoformat(timespec="seconds")
        label = scrub_secret_text(label)[:200]
        with closing(_connect(path)) as conn, conn:
            _setup(conn)
            row = conn.execute(
                "INSERT INTO simulation_runs (created, label, payload) VALUES (?, ?, ?)",
                (created, label, payload),
            )
            return {"id": row.lastrowid, "created": created, "label": label, **run}
    if action == "list":
        limit = request.get("limit", 30)
        before = request.get("before")
        if type(limit) is not int or not 1 <= limit <= 100:
            raise ValueError("List limit must be between 1 and 100")
        if before is not None and (type(before) is not int or not 1 <= before < 2**63):
            raise ValueError("List cursor must be an archive run ID")
        if not path.is_file():
            return {"runs": []}
        with closing(_connect(path)) as conn, conn:
            _setup(conn)
            rows = conn.execute(
                """SELECT id, created, label, json_extract(payload, '$.run.summary.events'),
                          json_extract(payload, '$.snapshot.sha256')
                   FROM simulation_runs WHERE (? IS NULL OR id < ?) ORDER BY id DESC LIMIT ?""",
                (before, before, limit),
            )
            return {"runs": [
                {"id": id_, "created": created, "label": label, "events": count, "sha256": checksum}
                for id_, created, label, count, checksum in rows
            ]}
    if action not in ("replay", "compare"):
        raise ValueError("Archive action must be record, list, replay or compare")
    id_ = request.get("id")
    if type(id_) is not int or not 1 <= id_ < 2**63:
        raise ValueError("Expected an archive run ID")
    if not path.is_file():
        raise ValueError(f"Simulation run {id_} does not exist")
    with closing(_connect(path)) as conn, conn:
        _setup(conn)
        row = conn.execute(
            "SELECT label, created, payload FROM simulation_runs WHERE id = ?", (id_,),
        ).fetchone()
    if row is None:
        raise ValueError(f"Simulation run {id_} does not exist")
    label, created, payload = row
    saved = json.loads(payload)
    baseline = _run(saved["snapshot"], saved["events"])
    result = {
        "id": id_, "label": label, "created": created,
        "baseline": baseline, "matches_recording": baseline == saved["run"],
    }
    if action == "replay":
        return result
    candidate_snapshot = _snapshot(request.get("rules"), request.get("version"))
    candidate = _run(candidate_snapshot, saved["events"])
    result["candidate"] = candidate
    sections = saved["snapshot"]["rules"].keys() | candidate_snapshot["rules"].keys()
    result["changed_sections"] = [
        key for key in sorted(sections)
        if saved["snapshot"]["rules"].get(key) != candidate_snapshot["rules"].get(key)
    ]
    result["changes"] = [
        {"index": before["index"], "baseline": before["actual"], "candidate": after["actual"],
         "baseline_policy": before["policy"], "candidate_policy": after["policy"]}
        for before, after in zip(baseline["steps"], candidate["steps"], strict=True)
        if before["actual"] != after["actual"] or before["policy"] != after["policy"]
    ]
    return result
