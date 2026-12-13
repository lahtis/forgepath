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


def test_router_uses_lighter_model_when_shared_budget_is_insufficient(monkeypatch):
    from forgepath.core.config import AgentConfig
    from forgepath.core.router import ModelRouter

    config = AgentConfig.from_dict({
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
