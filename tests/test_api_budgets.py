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
