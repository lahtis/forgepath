import json

import pytest

from forgepath.core.audit import AuditLog
from forgepath.core.config import AgentConfig, default_config_dict
from forgepath.core.memory import MemoryManager, MemoryRecord


def make_memory_config(tmp_path, *, enabled=True, provider="sqlite", fail_open=True):
    data = default_config_dict()
    data["memory"] = {
        "enabled": enabled,
        "provider": provider,
        "fail_open": fail_open,
        "project_isolation": True,
        "allow_write": True,
        "providers": {"sqlite": {"path": str(tmp_path / "mem.db")}},
    }
    return AgentConfig.from_dict(data)


def test_null_memory_disabled_returns_empty(tmp_path):
    cfg = make_memory_config(tmp_path, enabled=False, provider="none")
    mgr = MemoryManager(cfg, repo_path=tmp_path)
    assert mgr.search("anything") == []
    assert mgr.write(MemoryRecord(id="", project_id="p", record_type="note", summary="s"), allow_write=True) is None


def test_sqlite_search_and_write_with_permission(tmp_path):
    cfg = make_memory_config(tmp_path)
    audit = AuditLog(tmp_path / "audit.jsonl")
    mgr = MemoryManager(cfg, repo_path=tmp_path, audit_log=audit)
    try:
        # write denied without allow_write
        rec = MemoryRecord(id="", project_id="ignored", record_type="decision", summary="Use SQLite", content="Local memory")
        assert mgr.write(rec, allow_write=False) is None

        saved = mgr.write(rec, allow_write=True)
        assert saved is not None
        assert saved.project_id == str(tmp_path.resolve())

        results = mgr.search("SQLite")
        assert len(results) == 1
        assert results[0].record.summary == "Use SQLite"
    finally:
        mgr.close()

    events = [json.loads(line) for line in (tmp_path / "audit.jsonl").read_text(encoding="utf-8").splitlines()]
    assert any(e.get("event_type") == "memory" and e.get("tool") == "memory.write" and e.get("outcome") == "blocked" for e in events)
    assert any(e.get("event_type") == "memory" and e.get("tool") == "memory.write" and e.get("outcome") == "success" for e in events)
    assert any(e.get("event_type") == "memory" and e.get("tool") == "memory.search" and e.get("outcome") == "success" for e in events)


def test_sqlite_project_isolation(tmp_path):
    repo_a = tmp_path / "a"
    repo_b = tmp_path / "b"
    repo_a.mkdir()
    repo_b.mkdir()
    db_path = tmp_path / "shared.db"
    data = default_config_dict()
    data["memory"] = {
        "enabled": True,
        "provider": "sqlite",
        "project_isolation": True,
        "allow_write": True,
        "providers": {"sqlite": {"path": str(db_path)}},
    }
    cfg = AgentConfig.from_dict(data)
    mgr_a = MemoryManager(cfg, repo_path=repo_a)
    mgr_b = MemoryManager(cfg, repo_path=repo_b)
    try:
        mgr_a.write(MemoryRecord(id="", project_id="", record_type="note", summary="secret-a", content="a"), allow_write=True)
        mgr_b.write(MemoryRecord(id="", project_id="", record_type="note", summary="secret-b", content="b"), allow_write=True)
        assert [r.record.summary for r in mgr_a.search("secret")] == ["secret-a"]
        assert [r.record.summary for r in mgr_b.search("secret")] == ["secret-b"]
    finally:
        mgr_a.close()
        mgr_b.close()


def test_memory_fail_open_on_provider_error(tmp_path):
    cfg = make_memory_config(tmp_path)
    mgr = MemoryManager(cfg, repo_path=tmp_path)

    class BoomProvider:
        name = "sqlite"
        def search(self, query, *, project_id, limit=10):
            raise RuntimeError("boom")
        def write(self, record):
            raise RuntimeError("boom")
        def close(self):
            pass

    mgr._provider = BoomProvider()
    assert mgr.search("x") == []
    assert mgr.write(MemoryRecord(id="", project_id="p", record_type="note", summary="s"), allow_write=True) is None

    cfg2 = make_memory_config(tmp_path, fail_open=False)
    mgr2 = MemoryManager(cfg2, repo_path=tmp_path)
    mgr2._provider = BoomProvider()
    with pytest.raises(RuntimeError):
        mgr2.search("x")
    with pytest.raises(RuntimeError):
        mgr2.write(MemoryRecord(id="", project_id="p", record_type="note", summary="s"), allow_write=True)


def test_memory_delete_and_backup_restore(tmp_path):
    cfg = make_memory_config(tmp_path)
    db_path = tmp_path / "mem.db"
    mgr = MemoryManager(cfg, repo_path=tmp_path)
    try:
        saved = mgr.write(MemoryRecord(id="", project_id="", record_type="note", summary="keep", content="v1"), allow_write=True)
        assert saved is not None
        backup = tmp_path / "mem.db.bak"
        backup.write_bytes(db_path.read_bytes())

        assert mgr.delete(saved.id, allow_write=True) is True
        assert mgr.search("keep") == []
    finally:
        mgr.close()

    # Restore backup - deleted record should be visible again.
    db_path.write_bytes(backup.read_bytes())
    mgr2 = MemoryManager(cfg, repo_path=tmp_path)
    try:
        results = mgr2.search("keep")
        assert [r.record.summary for r in results] == ["keep"]
    finally:
        mgr2.close()


def test_memory_cloud_context_blocked_per_model_target(tmp_path):
    cfg = make_memory_config(tmp_path)
    mgr = MemoryManager(cfg, repo_path=tmp_path)
    try:
        mgr.write(MemoryRecord(id="", project_id="", record_type="note", summary="local note", content="secret"), allow_write=True)
        assert len(mgr.search("local", model_target_cloud=False)) == 1
        assert mgr.search("local", model_target_cloud=True) == []
    finally:
        mgr.close()


def test_memory_write_requires_config_allow_write(tmp_path):
    data = default_config_dict()
    data["memory"] = {
        "enabled": True,
        "provider": "sqlite",
        "allow_write": False,
        "providers": {"sqlite": {"path": str(tmp_path / "mem.db")}},
    }
    cfg = AgentConfig.from_dict(data)
    mgr = MemoryManager(cfg, repo_path=tmp_path)
    try:
        assert mgr.write(MemoryRecord(id="", project_id="p", record_type="note", summary="s"), allow_write=True) is None
    finally:
        mgr.close()


def test_memory_gbrain_provider_fails_open_to_null(tmp_path):
    data = default_config_dict()
    data["memory"] = {"enabled": True, "provider": "gbrain", "fail_open": True}
    cfg = AgentConfig.from_dict(data)
    mgr = MemoryManager(cfg, repo_path=tmp_path)
    try:
        assert mgr.search("anything") == []
    finally:
        mgr.close()
