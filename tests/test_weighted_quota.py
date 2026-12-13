import pytest

from forgepath.core.rate_limits import RateLimitTracker


@pytest.mark.parametrize("covered", [True, False])
def test_early_balance_keeps_uncertain_reservation(monkeypatch, covered):
    now = [0.0]
    monkeypatch.setattr("forgepath.core.rate_limits.time.monotonic", lambda: now[0])
    tracker = RateLimitTracker()
    key = ("pool", "", "account")
    budget = [(key, 86400, 100000, 86400)]
    request_window = [(key, 60, 2)]
    _, _, requests_a, tokens_a = tracker.reserve(request_window, budget, 20000)
    now[0] = 10
    tracker.settle(requests_a, tokens_a)
    now[0] = 12
    _, _, requests_b, tokens_b = tracker.reserve(request_window, budget, 12000)
    tracker.settle(requests_b, tokens_b, actual=10000)
    tracker.reconcile_tokens(key, 86400, 90000, 100000, [tokens_b[0]], 86400)
    assert tracker.reserve(request_window, [], 0)[1] == "request_quota"
    assert tracker.reserve([], budget, 70001)[1] == "weighted_token_budget"
    wait, _, requests, tokens = tracker.reserve([], budget, 70000)
    assert wait == 0
    tracker.settle(requests, tokens, unsent=True)

    if covered:
        tracker.reconcile_tokens(key, 86400, 75000, 100000, [tokens_a[0]], 86400)
        assert tracker.reserve([], budget, 75000)[0] == 0
    else:
        now[0] = 86400
        assert tracker.reserve([], [(key, 86400, 100000, 172800)], 100000)[0] == 0


def test_unsent_releases_both_reservations():
    tracker = RateLimitTracker()
    key = ("pool", "", "account")
    windows = [(key, 60, 1)]
    budget = [(key, 60, 10, float("inf"))]
    _, _, requests, tokens = tracker.reserve(windows, budget, 10)
    tracker.settle(requests, tokens, unsent=True)
    assert tracker.reserve(windows, budget, 10)[0] == 0


def test_router_uses_lighter_model_when_shared_budget_is_insufficient(monkeypatch, tmp_path):
    from forgepath.core.config import AgentConfig
    from forgepath.core.router import ModelRouter

    config = AgentConfig.from_dict({
        "agent": {"state_db": str(tmp_path / "state.sqlite")},
        "providers": {"test": {
            "base_url": "https://example.invalid/v1",
            "model": "heavy", "models": ["heavy", "light"], "model_switching": True,
            "quota": {"tpd": 30000, "output_token_estimate": 10000,
                      "budget_pool": "test", "multipliers": {"heavy": 5, "light": 2}},
        }},
        "roles": {"planner": ["test"], "coder": ["test"]},
    })
    calls = []

    def respond(**kwargs):
        calls.append(kwargs["ep"].model)
        return "ok", {"total_tokens": 5000}, None

    monkeypatch.setattr("forgepath.core.router.post_chat_completion", respond)
    result = ModelRouter.from_config(config).complete_messages(
        "coder", [{"role": "user", "content": "hello"}],
    )
    assert result.model_used == "light"
    assert calls == ["light"]


def test_sqlite_reservations_survive_router_recreation(tmp_path, monkeypatch):
    from forgepath.core.config import AgentConfig
    from forgepath.core.router import ModelRouter, ProvidersUnavailableError
    from forgepath.core.utils.safe_http_common import SafeHTTPError

    config = AgentConfig.from_dict({
        "agent": {"state_db": str(tmp_path / "shared.sqlite")},
        "providers": {"test": {
            "base_url": "https://example.invalid/v1", "model": "m",
            "quota": {"tpd": 30000, "output_token_estimate": 10000,
                      "budget_pool": "test", "multipliers": {"m": 2}},
        }},
        "roles": {"planner": ["test"], "coder": ["test"]},
    })
    messages = [{"role": "user", "content": "hello"}]
    calls = []

    def respond(**kwargs):
        calls.append(kwargs["ep"].model)
        raise SafeHTTPError("simulated read timeout", kind="timeout")

    monkeypatch.setattr("forgepath.core.router.post_chat_completion", respond)
    with pytest.raises(RuntimeError):
        ModelRouter.from_config(config).complete_messages("coder", messages)
    config.providers["test"].model = "backup"
    config.providers["test"].quota["multipliers"]["backup"] = 2
    with pytest.raises(ProvidersUnavailableError, match="weighted_token_budget"):
        ModelRouter.from_config(config).complete_messages("coder", messages)
    assert calls == ["m"]


def test_sqlite_reserves_atomically_across_connections(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from time import time

    from forgepath.core.state_db import StateDB

    path = tmp_path / "shared.sqlite"
    databases = [StateDB(path), StateDB(path)]
    barrier = Barrier(2)
    key = ("pool", "", "account")
    windows = [(key, 60, 2)]
    budgets = [(key, 86400, 100000, time() + 3600)]

    def reserve(db):
        barrier.wait()
        return db.reserve_quota(windows, budgets, 60000)

    with ThreadPoolExecutor(2) as executor:
        results = list(executor.map(reserve, databases))
    reservation, = [reservation for _, _, reservation in results if reservation]
    assert [reason for _, reason, _ in results if reason] == ["weighted_token_budget"]
    reopened = StateDB(path)
    reopened.settle_quota(reservation, actual=None, unsent=False, rejected=False)
    assert reopened.reserve_quota([], budgets, 40001)[1] == "weighted_token_budget"
    reopened.settle_quota(reservation, actual=20000, unsent=False, rejected=False)
    assert reopened.reserve_quota([], budgets, 80000)[0] == 0


def test_sqlite_uncertain_reservation_expires_in_new_process(tmp_path, monkeypatch):
    import os
    import subprocess
    import sys

    from forgepath.core.state_db import StateDB

    path = tmp_path / "shared.sqlite"
    key = ("pool", "", "account")
    monkeypatch.setattr("forgepath.core.state_db.time.time", lambda: 10.0)
    assert StateDB(path).reserve_quota([], [(key, 86400, 100000, 20.0)], 60000)[0] == 0
    script = """
import sys
from unittest.mock import patch

from forgepath.core.state_db import StateDB

db = StateDB(sys.argv[1])
budget = [(("pool", "", "account"), 86400, 100000, 40.0)]
with patch("forgepath.core.state_db.time.time", return_value=19.0):
    assert db.reserve_quota([], budget, 40001)[1] == "weighted_token_budget"
with patch("forgepath.core.state_db.time.time", return_value=20.0):
    assert db.reserve_quota([], budget, 100000)[0] == 0
"""
    subprocess.run(
        [sys.executable, "-c", script, str(path)],
        env={**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)},
        check=True,
    )


def test_shared_429_cooldown_survives_router_restart(tmp_path, monkeypatch, capsys):
    import json
    from contextlib import closing
    from email.message import Message
    from io import BytesIO
    from urllib.error import HTTPError

    from forgepath.core.config import AgentConfig
    from forgepath.core.router import ModelRouter, ProvidersUnavailableError
    from forgepath.core.state_db import StateDB

    now = [1000.0]
    monkeypatch.setattr("forgepath.core.state_db.time.time", lambda: now[0])
    path = tmp_path / "shared.sqlite"
    config = AgentConfig.from_dict({
        "agent": {"state_db": str(path), "rate_limits": {"enabled": True, "max_wait_seconds": 0}},
        "providers": {"test": {
            "base_url": "https://example.invalid/v1", "model": "primary",
            "quota": {"tpd": 100000, "budget_pool": "test", "retry_scope": "pool"},
        }},
        "roles": {"planner": ["test"], "coder": ["test"]},
    })
    calls = []

    def respond(**kwargs):
        endpoint = kwargs["ep"]
        calls.append(endpoint.model)
        if endpoint.model == "primary":
            headers = Message()
            headers["Retry-After"] = "40"
            raise HTTPError(endpoint.base_url, 429, "Too Many Requests", headers, BytesIO(b""))
        return "ok", {"total_tokens": 10}, None

    monkeypatch.setattr("forgepath.core.router.post_chat_completion", respond)
    messages = [{"role": "user", "content": "hello"}]
    with pytest.raises(RuntimeError, match="429|RATE_LIMIT"):
        ModelRouter.from_config(config).complete_messages("coder", messages)

    config.providers["test"].model = "backup"
    with pytest.raises(ProvidersUnavailableError, match="shared_quota_cooldown"):
        ModelRouter.from_config(config).complete_messages("coder", messages)
    events = [json.loads(line) for line in capsys.readouterr().err.splitlines() if line.startswith("{")]
    skip = next(event for event in events if event.get("reason") == "shared_quota_cooldown")
    assert skip["wait_seconds"] == 40
    assert skip["cooldown_until"] == 1040
    assert calls == ["primary"]

    db = StateDB(path)
    with closing(db._connect()) as conn:
        scope, expires = conn.execute("SELECT scope, expires FROM quota_cooldowns").fetchone()
    assert expires == 1040.0
    key = tuple(json.loads(scope))
    now[0] = 1005.0
    db.block_quota_budget(key, 1)
    assert StateDB(path).reserve_quota([], [(key, 86400, 100000, 2000)], 1)[:2] == (
        35.0, "shared_quota_cooldown",
    )
    other_key = (key[0], key[1], "different-credential")
    assert StateDB(path).reserve_quota([], [(other_key, 86400, 100000, 2000)], 1)[0] == 0
    now[0] = 1040.0
    assert ModelRouter.from_config(config).complete_messages("coder", messages).model_used == "backup"
    assert calls == ["primary", "backup"]
