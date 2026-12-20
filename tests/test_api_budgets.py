import pytest

from forgepath.core.api_budgets import BudgetRule, BudgetScope
from forgepath.core.config import AgentConfig
from forgepath.core.state_db import StateDB


def usage(ledger, scope, event, at, inputs, outputs, *, attempt=None):
    ledger.record_usage(scope, event, at, run_id="run", attempt_id=attempt or event,
                        model="model", input_tokens=inputs, output_tokens=outputs)


def test_allocations_expire_and_usage_is_isolated_across_reopen(tmp_path):
    path = tmp_path / "state.sqlite"
    ledger = StateDB(path).api_budgets
    paid = BudgetScope("one", "service", "paid")
    other = BudgetScope("two", "service", "paid")
    free = BudgetScope("one", "service", "free")
    ledger.allocate(paid, "short", 1, 100, expires_at=10)
    ledger.allocate(paid, "long", 1, 200)
    ledger.allocate(other, "short", 1, 50)
    usage(ledger, paid, "call", 2, 20, 40)
    usage(ledger, paid, "call", 2, 20, 40)
    usage(ledger, free, "call", 2, 9, None)
    ledger.correct(paid, "adjust", 3, "long", 15)
    with pytest.raises(ValueError, match="already recorded"):
        usage(ledger, paid, "duplicate", 2, 20, 40, attempt="call")

    ledger = StateDB(path).api_budgets
    assert ledger.summary(paid, 9)["remaining_tokens"] == 225
    assert ledger.summary(paid, 10)["remaining_tokens"] == 185
    assert ledger.summary(paid, 10)["requests"] == 1
    assert ledger.summary(other, 10)["remaining_tokens"] == 50
    assert ledger.summary(free, 10)["uncertain_requests"] == 1
    assert ledger.summary(free, 10)["remaining_tokens"] is None


def test_period_boundary_and_correction_of_consumed_tokens(tmp_path):
    ledger = StateDB(tmp_path / "state.sqlite").api_budgets
    paid = BudgetScope("project", "service", "paid")
    ledger.allocate(paid, "grant", 0, 100)
    usage(ledger, paid, "first", 9, 60, 30)
    ledger.correct(paid, "adjust", 10, "grant", 20)
    assert ledger.summary(paid, 10)["remaining_tokens"] == -10
    ledger.allocate(paid, "additional", 11, 25)
    assert ledger.summary(paid, 11)["remaining_tokens"] == 15
    with pytest.raises(ValueError, match="Correction exceeds"):
        ledger.correct(paid, "bad-adjust", 11, "grant", 81)

    rule = BudgetRule.from_dict({"mode": "period", "period_start": 0, "period_seconds": 10,
                                 "token_limit": 100}, "paid")
    usage(ledger, paid, "second", 10, 4, 6)
    assert ledger.summary(paid, 9, rule)["remaining_tokens"] == 10
    assert ledger.summary(paid, 10, rule)["remaining_tokens"] == 90
    assert ledger.summary(paid, 10, rule)["period_end"] == 20


def test_config_round_trips_budget_rules(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text('''
[providers.example]
base_url = "https://example.invalid/v1"
model = "example"
[roles.planner]
chain = ["example"]

[roles.coder]
chain = ["example"]

[api_budgets]
project_id = "project"
[api_budgets.services.example.paid]
enabled = true
mode = "balance"
money_limit_minor = 400
currency = "USD"
''')
    config = AgentConfig.load(path, read_dotenv=False)
    assert config.api_budgets.services["example"]["paid"].money_limit_minor == 400
    assert AgentConfig.from_dict(config.to_dict()).api_budgets == config.api_budgets
    with pytest.raises(ValueError, match="project_id"):
        AgentConfig.from_dict({"api_budgets": {"services": {"example": {}}}})


def test_parallel_reservations_release_unsent_and_keep_estimated_usage(tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    path = tmp_path / "state.sqlite"
    ledger = StateDB(path).api_budgets
    scope = BudgetScope("project", "service", "paid")
    rule = BudgetRule(enabled=True)
    ledger.allocate(scope, "funding", 1, 100)

    def reserve(ledger):
        return ledger.reserve(scope, 2, rule, input_tokens=20, output_tokens=40, model="m", run_id="run")

    second = StateDB(path).api_budgets
    with ThreadPoolExecutor(max_workers=2) as workers:
        outcomes = list(workers.map(reserve, (ledger, second)))
    held = [reservation for reservation, _ in outcomes if reservation]
    assert len(held) == 1
    assert second.pending(scope)[0]["id"] == held[0]
    assert ledger.summary(scope, 2)["reserved_tokens"] == 60
    assert ledger.summary(scope, 2)["available_tokens"] == 40
    assert (None, "api_budget_tokens_exhausted") in outcomes
    second.settle(held[0], unsent=True)
    assert ledger.summary(scope, 2)["requests"] == 0
    reservation, reason = reserve(ledger)
    assert reason is None
    ledger.settle(reservation, input_tokens=12)
    ledger.settle(reservation, input_tokens=12)
    summary = second.summary(scope, 2)
    assert summary["remaining_tokens"] == 48
    assert summary["uncertain_requests"] == 1
    assert summary["requests"] == 1


def test_router_blocks_unfunded_paid_fallback_and_free_period_renews(tmp_path, monkeypatch):
    from forgepath.core.api_budgets import ApiBudgetConfig
    from forgepath.core.providers.openai_compat import ProviderEndpoint
    from forgepath.core.router import ModelRouter, ProvidersUnavailableError
    from forgepath.core.routing_simulation import VirtualClock

    now = VirtualClock(epoch=100)
    free = ProviderEndpoint("free", "https://free.example/v1", "m", tier="free", extra_body={"max_tokens": 1})
    paid = ProviderEndpoint("paid", "https://paid.example/v1", "m", tier="paid")
    db = StateDB(tmp_path / "state.sqlite")
    free_scope = BudgetScope("project", "free", "free")
    usage(db.api_budgets, free_scope, "fill", 100, 100, 0)
    router = ModelRouter({"coder": [free, paid]}, clock=now, state_db=db, model_policy="off")
    router.api_budgets = ApiBudgetConfig("project", {
        "free": {"free": BudgetRule(True, "period", token_limit=100, period_start=100, period_seconds=60)},
    })
    calls = []

    def respond(endpoint, *_args, **_kwargs):
        calls.append(endpoint.name)
        return ("ok", {"prompt_tokens": 2, "completion_tokens": 1}, "stop", 200, {})

    monkeypatch.setattr(router, "_call_provider", respond)
    with pytest.raises(ProvidersUnavailableError, match="api_budget_route_disabled"):
        router.complete("coder", "system", "prompt")
    assert calls == []
    now.sleep(60)
    reply = router.complete("coder", "system", "prompt")
    assert reply.provider_used == "free"
    assert calls == ["free"]
    assert db.api_budgets.summary(free_scope, 160, router.api_budgets.services["free"]["free"])["remaining_tokens"] == 97


def test_monetary_cap_reserves_at_configured_price_and_fails_closed(tmp_path):
    ledger = StateDB(tmp_path / "state.sqlite").api_budgets
    scope = BudgetScope("project", "service", "paid")
    rule = BudgetRule.from_dict({
        "enabled": True, "mode": "unlimited", "money_limit_minor": 1, "currency": "USD",
        "prices": {"known": {"input_minor_per_million": 10_000,
                             "output_minor_per_million": 10_000, "source": "test price list"}},
    }, "paid")

    def reserve(model):
        return ledger.reserve(scope, 1, rule, input_tokens=20, output_tokens=40, model=model, run_id="run")

    assert reserve("unknown") == (None, "api_budget_price_unavailable")
    first, reason = reserve("known")
    assert reason is None
    assert reserve("known") == (None, "api_budget_money_exhausted")
    ledger.settle(first, input_tokens=10, output_tokens=10)
    assert ledger.summary(scope, 1, rule)["cost_numerator_by_currency"] == {"USD": 200_000}
    assert reserve("known")[1] is None



def test_api_budget_cli_allocates_and_reports_local_usage(tmp_path, monkeypatch, capsys):
    import io
    import json
    import time

    from forgepath.cli._parser import main
    from forgepath.core.state_db import ProviderHealthRow

    database = tmp_path / "state.sqlite"
    config = tmp_path / "config.toml"
    config.write_text(f"""
[agent]
state_db = "{database}"
[providers.service]
base_url = "https://example.invalid/v1"
model = "model"
tier = "free"
[roles]
planner = ["service"]
coder = ["service"]
[api_budgets]
project_id = "project"
[api_budgets.services.service.paid]
enabled = true
mode = "balance"
""")
    db = StateDB(database)
    now = int(time.time())
    usage(db.api_budgets, BudgetScope("project", "service", "free"), "call", now, 12, 7)
    usage(db.api_budgets, BudgetScope("separate", "other-service", "free"), "call", now, 99, 99)
    db.save_provider_health(ProviderHealthRow("service", "model", open_until=now + 120,
                                               last_error_code="RATE_LIMIT_EXCEEDED"))
    options = ["--repo", str(tmp_path), "--config", str(config)]
    request = {"project_id": "project", "service": "service", "tokens": 150, "expires_at": now + 600}
    for project in ("wrong-project", "project"):
        monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps({**request, "project_id": project})))
        assert main(["api-budgets", "allocate", *options]) == (0 if project == "project" else 2)
        capsys.readouterr()

    assert main(["api-budgets", "report", *options]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["project_id"] == "project"
    free, paid = report["routes"]
    assert free["route"] == "free"
    assert (free["requests"], free["input_tokens"], free["output_tokens"]) == (1, 12, 7)
    assert free["cooldowns"] == [{"model": "model", "until": now + 120, "reason": "RATE_LIMIT_EXCEEDED"}]
    assert paid["route"] == "paid"
    assert paid["granted_tokens"] == paid["available_tokens"] == 150
