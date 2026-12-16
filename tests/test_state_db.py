import io
import json
import time
import urllib.error
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

from forgepath.cli._parser import main
from forgepath.core.config import default_config_dict, write_config_file
from forgepath.core.providers.openai_compat import CompletionResult, ProviderEndpoint
from forgepath.core.router import ModelRouter
from forgepath.core.state_db import ProviderHealthRow, QuotaLimitRow, StateDB


def test_concurrent_model_stats_updates_across_database_instances(tmp_path):
    path = tmp_path / "state.sqlite3"
    databases = [StateDB(path) for _ in range(6)]

    def record_calls(db):
        for _ in range(30):
            db.record_model_stat(provider="p1", model="m1", success=False, latency_ms=5, failure_class="timeout")

    with ThreadPoolExecutor(max_workers=len(databases)) as pool:
        list(pool.map(record_calls, databases))

    row = databases[0].get_model_stats("p1", "m1")
    assert row is not None
    assert row.calls == row.errors == 180
    assert row.total_latency_ms == 900
    assert row.failure_class_counts == {"timeout": 180}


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

    monkeypatch.setattr("forgepath.core.router.post_chat_completion", fail_then_ok)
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

    monkeypatch.setattr("forgepath.core.router.post_chat_completion", fail_then_ok)
    resp = router.complete("coder", "s", "u")
    assert resp.provider_used == "p2"

    s1 = db.get_model_stats("p1", "m1")
    s2 = db.get_model_stats("p2", "m2")
    assert s1 is not None and s1.calls == 1 and s1.errors == 1
    assert s1.last_failure_class is not None
    assert s2 is not None and s2.calls == 1 and s2.successes == 1


def test_model_stats_reset_when_identity_changes(tmp_path):
    db = StateDB(tmp_path / "state.sqlite3")
    db.record_model_stat(provider="p1", model="m1", success=True, latency_ms=10, system_fingerprint="fp1")
    db.record_model_stat(provider="p1", model="m1", success=False, latency_ms=20, system_fingerprint="fp1", error_code="E", failure_class="X")
    row = db.get_model_stats("p1", "m1")
    assert row is not None
    assert row.calls == 2 and row.errors == 1

    # fingerprint changes -> stats reset/isolate
    db.record_model_stat(provider="p1", model="m1", success=True, latency_ms=30, system_fingerprint="fp2")
    row2 = db.get_model_stats("p1", "m1")
    assert row2 is not None
    assert row2.calls == 1
    assert row2.successes == 1
    assert row2.errors == 0


def test_model_quality_isolated_by_identity(tmp_path):
    db = StateDB(tmp_path / "state.sqlite3")
    db.record_model_quality(run_id="r1", provider="p1", model="m1", source="live", task_class="bug_fix", mode="diff", passed=False, retries=0, duration_ms=10, prompt_version=8, model_identity="fp1")
    db.record_model_quality(run_id="r2", provider="p1", model="m1", source="live", task_class="bug_fix", mode="diff", passed=False, retries=0, duration_ms=10, prompt_version=8, model_identity="fp1")
    rows = db.load_model_quality("bug_fix", "diff", prompt_version=8)
    assert len(rows) == 1 and rows[0].samples == 2

    # new identity should not mix with old
    db.record_model_quality(run_id="r3", provider="p1", model="m1", source="live", task_class="bug_fix", mode="diff", passed=True, retries=0, duration_ms=10, prompt_version=8, model_identity="fp2")
    rows2 = db.load_model_quality("bug_fix", "diff", prompt_version=8)
    assert len(rows2) == 1
    assert rows2[0].samples == 1
    assert rows2[0].weighted_passes > 0


def test_quota_upserts_preserve_sources_and_ignore_stale_observations(tmp_path):
    path = tmp_path / "state.sqlite3"
    db = StateDB(path)
    observed = QuotaLimitRow(
        "provider", "model", "unknown", "endpoint", "tokens", None, 100, 5, None,
        "response_header", 200,
    )
    configured = replace(observed, source="configuration", limit=200, remaining=None, observed_at=None)
    assert db.save_quota_limits([observed, configured]) == 2
    assert db.save_quota_limits([replace(observed, observed_at=199, remaining=100)]) == 0
    rows = {row.source: row for row in StateDB(path).load_quota_limits(provider="provider")}
    assert rows["response_header"].remaining == 5
    assert rows["response_header"].period_seconds is None
    assert rows["configuration"].limit == 200
    assert rows["configuration"].remaining is None


def test_router_persists_quota_windows_from_successes_and_errors(tmp_path, monkeypatch):
    db = StateDB(tmp_path / "state.sqlite3")
    groq = ProviderEndpoint("hosted-alias", "https://api.groq.com/openai/v1", "m1")
    other = ProviderEndpoint("other", "https://provider.example/v1", "m2")

    def respond(ep, **kwargs):
        if ep is groq:
            headers = {
                "X-RateLimit-Limit-Requests": "1000",
                "X-RateLimit-Remaining-Requests": "0",
                "X-RateLimit-Reset-Requests": "2m",
                "X-RateLimit-Limit-Tokens": "8000",
            }
            raise urllib.error.HTTPError(ep.base_url, 429, "Throttled", headers, io.BytesIO())
        return CompletionResult(
            "ok", http_status=200, rate_limit_headers={"x-ratelimit-remaining-tokens": "9"},
        )

    monkeypatch.setattr("forgepath.core.router.post_chat_completion_result", respond)
    router = ModelRouter({"coder": [groq, other]}, state_db=db)
    assert router.complete("coder", "s", "u").provider_used == "other"
    rows = {(row.provider, row.dimension): row for row in db.load_quota_limits()}
    requests = rows["hosted-alias", "requests"]
    assert (requests.period_seconds, requests.limit, requests.remaining) == (86400, 1000, 0)
    assert requests.reset_at == requests.observed_at + 120
    assert rows["hosted-alias", "tokens"].period_seconds == 60
    tokens = rows["other", "tokens"]
    assert (tokens.period_seconds, tokens.limit, tokens.remaining, tokens.scope) == (None, None, 9, "unknown")


def test_quota_cli_imports_provider_limits(tmp_path, capsys):
    data = default_config_dict()
    data["agent"]["state_db"] = str(tmp_path / "state.sqlite3")
    config = write_config_file(tmp_path / "config.toml", data)
    quota_file = tmp_path / "limits.json"
    entries = [
        {
            "provider": "groq", "model": "openai/gpt-oss-120b",
            "scope": "organization", "scope_id": "org", "source": "console",
            "limits": {"rpm": 30, "rpd": 1000, "tpm": 8000, "tpd": 200000},
        },
        {
            "provider": "other", "model": "other-model",
            "scope": "project", "scope_id": "project-low", "limits": {"itpm": 5000},
        },
    ]
    quota_file.write_text(json.dumps(entries), encoding="utf-8")
    command = ["providers", "quotas", "--config", str(config), "--json"]
    assert main([*command, "--import-limits", str(quota_file)]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["updated"] == 5
    assert len(payload["quotas"]) == 5
    assert all(row["observed_at"] is None and row["remaining"] is None for row in payload["quotas"])
    assert main([*command, "--provider", "other"]) == 0
    [row] = json.loads(capsys.readouterr().out)["quotas"]
    assert (row["dimension"], row["period_seconds"], row["limit"]) == ("input_tokens", 60, 5000)

    entries[0]["limits"]["rpm"] = 99
    entries[1]["limits"]["tpm"] = True
    quota_file.write_text(json.dumps(entries), encoding="utf-8")
    assert main([*command, "--import-limits", str(quota_file)]) == 2
    assert main([*command, "--provider", "groq"]) == 0
    rows = json.loads(capsys.readouterr().out)["quotas"]
    assert [row["limit"] for row in rows if row["dimension"] == "requests" and row["period_seconds"] == 60] == [30]


def test_model_task_stats_are_recorded_by_task_class(tmp_path, monkeypatch):
    from forgepath.core.state_db import StateDB

    db = StateDB(tmp_path / "state.sqlite3")
    monkeypatch.setenv("FORGEPATH_TASK_CLASS", "rename")
    db.record_model_success("groq", "m1", latency_ms=100)
    db.record_model_error("groq", "m1", "TIMEOUT", "provider_temporary", latency_ms=200)
    monkeypatch.setenv("FORGEPATH_TASK_CLASS", "refactor")
    db.record_model_success("groq", "m1", latency_ms=50)

    rows = db.get_all_model_task_stats(provider="groq", model="m1")
    by_class = {r.task_class: r for r in rows}
    assert set(by_class) == {"rename", "refactor"}
    assert by_class["rename"].calls == 2
    assert by_class["rename"].successes == 1
    assert by_class["rename"].errors == 1
    assert by_class["refactor"].calls == 1
    assert by_class["refactor"].successes == 1

    # aggregate model_stats still includes all calls
    agg = db.get_model_stats("groq", "m1")
    assert agg is not None
    assert agg.calls == 3
    assert agg.successes == 2
    assert agg.errors == 1
