from __future__ import annotations

import json
from types import SimpleNamespace

from forgepath.cli._providers import cmd_check
from forgepath.core.config import AgentConfig, default_config_dict, write_config_file
from forgepath.core.state_db import StateDB


def _write_cfg(tmp_path):
    data = default_config_dict()
    data["providers"] = {
        "groq": {
            "base_url": "https://api.groq.com/openai/v1",
            "model": "old-model",
            "api_key_env": "GROQ_API_KEY",
        }
    }
    data["roles"]["coder"]["chain"] = ["groq"]
    data["roles"]["planner"]["chain"] = ["groq"]
    data["agent"]["state_db"] = str(tmp_path / "state.sqlite3")
    cfg_path = tmp_path / "config.toml"
    write_config_file(cfg_path, data)
    return cfg_path


def test_providers_check_suggest_uses_model_stats(tmp_path, monkeypatch, capsys):
    cfg_path = _write_cfg(tmp_path)
    cfg = AgentConfig.load(cfg_path)
    db = StateDB(cfg.state_db_path)
    db.record_model_success("groq", "new-model-a", latency_ms=100)
    for _ in range(5):
        db.record_model_success("groq", "new-model-a", latency_ms=120)
    for _ in range(2):
        db.record_model_error("groq", "new-model-b", "TIMEOUT", "provider_temporary", latency_ms=500)
    db.record_model_success("groq", "new-model-b", latency_ms=500)

    monkeypatch.setattr(
        "forgepath.cli._providers._fetch_models",
        lambda *a, **k: (["new-model-a", "new-model-b", "other-model"], None),
    )

    args = SimpleNamespace(
        repo=str(tmp_path),
        config=str(cfg_path),
        json=True,
        no_mark=True,
        timeout=5.0,
        suggest=True,
    )
    rc = cmd_check(args)
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["suggest"] is True
    result = out["results"][0]
    assert result["provider"] == "groq"
    assert result["model_available"] is False
    sug = result["suggestion"]
    assert sug["suggested_model"] == "new-model-a"
    assert sug["suggestion_reason"] in {"best_evidence", "limited_evidence"}
    assert sug["suggestion_confidence"] in {"high", "low"}
    top = sug["candidates"][0]
    assert top["model"] == "new-model-a"
    assert top["calls"] >= 5
    assert "model_stats" in top["evidence_source"]


def test_providers_check_suggest_no_write_without_apply(tmp_path, monkeypatch, capsys):
    cfg_path = _write_cfg(tmp_path)
    before = cfg_path.read_text(encoding="utf-8")
    monkeypatch.setattr(
        "forgepath.cli._providers._fetch_models",
        lambda *a, **k: (["new-model-a"], None),
    )
    args = SimpleNamespace(
        repo=str(tmp_path),
        config=str(cfg_path),
        json=True,
        no_mark=True,
        timeout=5.0,
        suggest=True,
    )
    rc = cmd_check(args)
    assert rc == 0
    after = cfg_path.read_text(encoding="utf-8")
    assert after == before


def test_providers_check_suggest_prefers_task_class_stats(tmp_path, monkeypatch, capsys):
    cfg_path = _write_cfg(tmp_path)
    cfg = AgentConfig.load(cfg_path)
    db = StateDB(cfg.state_db_path)
    # Globally model-b looks better
    for _ in range(6):
        db.record_model_success("groq", "new-model-b", latency_ms=100)
    for _ in range(6):
        db.record_model_success("groq", "new-model-a", latency_ms=100)
    db.record_model_error("groq", "new-model-a", "ERR", "content_failure", latency_ms=100)
    # But for rename task class, model-a is clearly better
    for _ in range(6):
        db.record_model_success("groq", "new-model-a", latency_ms=90, task_class="rename")
    for _ in range(6):
        db.record_model_error("groq", "new-model-b", "ERR", "content_failure", latency_ms=200, task_class="rename")

    monkeypatch.setattr(
        "forgepath.cli._providers._fetch_models",
        lambda *a, **k: (["new-model-a", "new-model-b"], None),
    )

    args = SimpleNamespace(
        repo=str(tmp_path),
        config=str(cfg_path),
        json=True,
        no_mark=True,
        timeout=5.0,
        suggest=True,
        task_class="rename",
    )
    rc = cmd_check(args)
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    sug = out["results"][0]["suggestion"]
    assert out["task_class"] == "rename"
    assert sug["suggested_model"] == "new-model-a"
    assert sug["candidates"][0]["task_class"] == "rename"
    assert "model_task_stats" in sug["candidates"][0]["evidence_source"]


def test_providers_suggest_apply_requires_opt_in(tmp_path, monkeypatch, capsys):
    cfg_path = _write_cfg(tmp_path)
    monkeypatch.setattr(
        "forgepath.cli._providers._fetch_models",
        lambda *a, **k: (["new-model-a", "new-model-b", "other-model"], None),
    )
    args = SimpleNamespace(
        repo=str(tmp_path), config=str(cfg_path), json=True, no_mark=True, timeout=5.0,
        suggest=True, apply=True, force_apply=True, task_class=None,
    )
    rc = cmd_check(args)
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    rec = out["results"][0]["apply"]
    assert rec["applied"] is False
    assert rec["reason"] == "auto_sync_models_not_apply"


def test_providers_suggest_apply_writes_data_driven_1to1(tmp_path, monkeypatch, capsys):
    cfg_path = _write_cfg(tmp_path)
    import tomllib
    cfg_data = tomllib.loads(cfg_path.read_text(encoding="utf-8"))
    # use family-matching names so data-driven 1:1 guardrail can pass
    cfg_data["providers"]["groq"]["model"] = "acme-chat-1"
    cfg_data["agent"]["auto_sync_models"] = "apply"
    cfg_data["agent"]["audit_log"] = str(tmp_path / "audit.jsonl")
    write_config_file(cfg_path, cfg_data)
    cfg = AgentConfig.load(cfg_path)
    db = StateDB(cfg.state_db_path)
    for _ in range(6):
        db.record_model_success("groq", "acme-chat-2", latency_ms=100)
    monkeypatch.setattr(
        "forgepath.cli._providers._fetch_models",
        lambda *a, **k: (["acme-chat-2", "other-model"], None),
    )
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    args = SimpleNamespace(
        repo=str(tmp_path), config=str(cfg_path), json=True, no_mark=True, timeout=5.0,
        suggest=True, apply=True, force_apply=True, task_class=None,
    )
    rc = cmd_check(args)
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    rec = out["results"][0]["apply"]
    assert rec["applied"] is True
    assert rec["reason"] == "applied_data_driven_1to1"
    new_cfg = tomllib.loads(cfg_path.read_text(encoding="utf-8"))
    assert new_cfg["providers"]["groq"]["model"] == "acme-chat-2"
    bak = cfg_path.with_suffix(cfg_path.suffix + ".bak")
    assert bak.exists()
    old_cfg = tomllib.loads(bak.read_text(encoding="utf-8"))
    assert old_cfg["providers"]["groq"]["model"] == "acme-chat-1"
    audit_lines = (tmp_path / "audit.jsonl").read_text(encoding="utf-8").strip().splitlines()
    events = [json.loads(line) for line in audit_lines]
    sync_events = [e for e in events if e.get("event_type") == "config_model_sync"]
    assert any(e.get("outcome") == "success" and e.get("details", {}).get("applied") is True for e in sync_events)



def test_providers_suggest_apply_refuses_low_confidence(tmp_path, monkeypatch, capsys):
    cfg_path = _write_cfg(tmp_path)
    import tomllib
    cfg_data = tomllib.loads(cfg_path.read_text(encoding="utf-8"))
    cfg_data["agent"]["auto_sync_models"] = "apply"
    write_config_file(cfg_path, cfg_data)
    monkeypatch.setattr(
        "forgepath.cli._providers._fetch_models",
        lambda *a, **k: (["new-model-a", "new-model-b"], None),
    )
    monkeypatch.delenv("CI", raising=False)
    args = SimpleNamespace(
        repo=str(tmp_path), config=str(cfg_path), json=True, no_mark=True, timeout=5.0,
        suggest=True, apply=True, force_apply=True, task_class=None,
    )
    rc = cmd_check(args)
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    rec = out["results"][0]["apply"]
    assert rec["applied"] is False
    assert rec["reason"] in {"insufficient_confidence", "insufficient_sample", "no_data_backed_candidate"}


def test_providers_suggest_apply_refuses_in_ci_without_force(tmp_path, monkeypatch, capsys):
    cfg_path = _write_cfg(tmp_path)
    import tomllib
    cfg_data = tomllib.loads(cfg_path.read_text(encoding="utf-8"))
    cfg_data["providers"]["groq"]["model"] = "acme-chat-1"
    cfg_data["agent"]["auto_sync_models"] = "apply"
    write_config_file(cfg_path, cfg_data)
    cfg = AgentConfig.load(cfg_path)
    db = StateDB(cfg.state_db_path)
    for _ in range(6):
        db.record_model_success("groq", "acme-chat-2", latency_ms=100)
    monkeypatch.setattr("forgepath.cli._providers._fetch_models", lambda *a, **k: (["acme-chat-2"], None))
    monkeypatch.setenv("CI", "true")
    args = SimpleNamespace(
        repo=str(tmp_path), config=str(cfg_path), json=False, no_mark=True, timeout=5.0,
        suggest=True, apply=True, force_apply=False, task_class=None,
    )
    rc = cmd_check(args)
    assert rc == 0
    out = capsys.readouterr().out
    assert "ci_requires_force_apply" in out
