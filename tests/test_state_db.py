import time

from coding_agent.core.providers.openai_compat import ProviderEndpoint
from coding_agent.core.router import ModelRouter
from coding_agent.core.state_db import ProviderHealthRow, StateDB


def test_state_db_provider_health_roundtrip(tmp_path):
    db = StateDB(tmp_path / "state.sqlite3")
    row = ProviderHealthRow(
        provider="p1",
        model="m1",
        failures=2,
        open_until=time.time() + 60,
        half_open=False,
        last_error_code="RATE_LIMIT",
        cooldown_level=2,
        latency_ema_ms=123.4,
        updated_at=time.time(),
    )
    db.save_provider_health(row)
    rows = db.load_provider_health()
    assert len(rows) == 1
    got = rows[0]
    assert got.provider == "p1"
    assert got.model == "m1"
    assert got.failures == 2
    assert got.cooldown_level == 2
    assert got.last_error_code == "RATE_LIMIT"
    assert got.latency_ema_ms == 123.4


def test_router_persists_and_loads_provider_health(tmp_path, monkeypatch):
    db_path = tmp_path / "state.sqlite3"
    ep1 = ProviderEndpoint("p1", "http://a/v1", "m1")
    ep2 = ProviderEndpoint("p2", "http://b/v1", "m2")

    db = StateDB(db_path)
    router = ModelRouter({"coder": [ep1, ep2]}, cooldown_seconds=60, state_db=db)

    def fail_then_ok(ep, api_key, system_prompt=None, user_prompt=None, temperature=0.1, messages=None):
        if ep.name == "p1":
            raise RuntimeError("boom")
        return "ok"

    monkeypatch.setattr("coding_agent.core.router.post_chat_completion", fail_then_ok)
    resp = router.complete("coder", "s", "u")
    assert resp.provider_used == "p2"

    # New router process/load should see p1 health persisted
    db2 = StateDB(db_path)
    router2 = ModelRouter({"coder": [ep1, ep2]}, cooldown_seconds=60, state_db=db2)
    h = router2._health.get(("p1", "m1"))
    assert h is not None
    assert h.failures >= 1
    # usage totals persisted
    assert db2.get_usage("llm_calls_total") >= 1


def test_state_db_model_stats_roundtrip(tmp_path):
    db = StateDB(tmp_path / "state.sqlite3")
    db.record_model_stat(provider="p1", model="m1", success=True, latency_ms=100.0)
    db.record_model_stat(provider="p1", model="m1", success=False, latency_ms=50.0, error_code="RATE_LIMIT", failure_class="RATE_LIMIT_EXCEEDED")
    db.record_model_stat(provider="p1", model="m1", success=False, latency_ms=20.0, error_code="RATE_LIMIT", failure_class="RATE_LIMIT_EXCEEDED")

    row = db.get_model_stats("p1", "m1")
    assert row is not None
    assert row.calls == 3
    assert row.successes == 1
    assert row.errors == 2
    assert row.latency_count == 3
    assert row.total_latency_ms == 170.0
    assert row.last_failure_class == "RATE_LIMIT_EXCEEDED"
    assert row.failure_class_counts == {"RATE_LIMIT_EXCEEDED": 2}

    all_rows = db.get_all_model_stats()
    assert len(all_rows) == 1
    assert all_rows[0].provider == "p1"


def test_router_records_model_stats(tmp_path, monkeypatch):
    db = StateDB(tmp_path / "state.sqlite3")
    ep1 = ProviderEndpoint("p1", "http://a/v1", "m1")
    ep2 = ProviderEndpoint("p2", "http://b/v1", "m2")
    router = ModelRouter({"coder": [ep1, ep2]}, cooldown_seconds=60, state_db=db)

    def fail_then_ok(ep, api_key, system_prompt=None, user_prompt=None, temperature=0.1, messages=None):
        if ep.name == "p1":
            raise RuntimeError("boom")
        return "ok"

    monkeypatch.setattr("coding_agent.core.router.post_chat_completion", fail_then_ok)
    resp = router.complete("coder", "s", "u")
    assert resp.provider_used == "p2"

    s1 = db.get_model_stats("p1", "m1")
    s2 = db.get_model_stats("p2", "m2")
    assert s1 is not None and s1.calls == 1 and s1.errors == 1
    assert s1.last_failure_class is not None
    assert s2 is not None and s2.calls == 1 and s2.successes == 1
