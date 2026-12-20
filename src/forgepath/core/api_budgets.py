"""Project API budget settings and durable usage accounting."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable
from contextlib import closing
from dataclasses import asdict, dataclass, field

SCHEMA = """
CREATE TABLE IF NOT EXISTS api_budget_reservations (
    id TEXT PRIMARY KEY,
    project TEXT NOT NULL,
    service TEXT NOT NULL,
    route TEXT NOT NULL,
    at INTEGER NOT NULL,
    input_tokens INTEGER NOT NULL,
    output_tokens INTEGER NOT NULL,
    model TEXT NOT NULL,
    run_id TEXT NOT NULL,
    pricing TEXT
);
CREATE INDEX IF NOT EXISTS api_budget_reservation_scope
    ON api_budget_reservations(project, service, route);

CREATE TABLE IF NOT EXISTS api_budget_events (
    sequence INTEGER PRIMARY KEY,
    project TEXT NOT NULL,
    service TEXT NOT NULL,
    route TEXT NOT NULL CHECK(route IN ('free', 'paid', 'local')),
    event_id TEXT NOT NULL,
    recorded_at INTEGER NOT NULL,
    payload TEXT NOT NULL,
    UNIQUE(project, service, route, event_id)
);
CREATE INDEX IF NOT EXISTS api_budget_event_time
    ON api_budget_events(project, service, route, recorded_at, sequence);
CREATE UNIQUE INDEX IF NOT EXISTS api_budget_attempt
    ON api_budget_events(project, service, route, json_extract(payload, '$.run_id'),
                         json_extract(payload, '$.attempt_id'))
    WHERE json_extract(payload, '$.kind')='usage';
"""

_ROUTES = {"free", "paid", "local"}


def _integer(value: object, label: str, *, minimum: int = 0) -> int:
    if type(value) is not int or not minimum <= value < 2**63:
        raise ValueError(f"{label} must be an integer >= {minimum}")
    return value


def _identifier(value: object, label: str) -> str:
    if not isinstance(value, str) or not value.strip() or not value.isprintable():
        raise ValueError(f"{label} must be a non-empty printable string")
    return value


@dataclass(frozen=True)
class BudgetRule:
    enabled: bool = False
    mode: str = "balance"
    token_limit: int | None = None
    period_start: int | None = None
    period_seconds: int | None = None
    money_limit_minor: int | None = None
    currency: str | None = None
    prices: dict[str, dict] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, raw: dict, route: str) -> BudgetRule:
        if set(raw) - set(cls.__dataclass_fields__):
            raise ValueError("Unknown API budget rule setting")
        rule = cls(**raw)
        if type(rule.enabled) is not bool or rule.mode not in ("balance", "period", "unlimited"):
            raise ValueError("Invalid API budget rule mode or enabled flag")
        if rule.mode == "period":
            _integer(rule.token_limit, "token_limit")
            _integer(rule.period_start, "period_start")
            _integer(rule.period_seconds, "period_seconds", minimum=1)
        elif any(value is not None for value in (rule.token_limit, rule.period_start, rule.period_seconds)):
            raise ValueError("Token limit and period fields require period mode")
        if rule.mode == "balance" and route != "paid":
            raise ValueError("Only paid routes support token allocations")
        if rule.money_limit_minor is not None:
            _integer(rule.money_limit_minor, "money_limit_minor")
            if route != "paid" or not isinstance(rule.currency, str) or not (
                len(rule.currency) == 3 and rule.currency.isascii() and rule.currency.isalpha()
                and rule.currency.isupper()
            ):
                raise ValueError("A monetary cap requires a paid route and an uppercase currency code")
        elif rule.currency is not None:
            raise ValueError("Currency requires money_limit_minor")
        if not isinstance(rule.prices, dict) or (rule.prices and rule.money_limit_minor is None):
            raise ValueError("Model prices require a monetary cap")
        for model, quote in rule.prices.items():
            _identifier(model, "priced model")
            if not isinstance(quote, dict) or set(quote) != {
                "input_minor_per_million", "output_minor_per_million", "source",
            }:
                raise ValueError("A model price needs input and output prices per million tokens and a source")
            _integer(quote["input_minor_per_million"], "input price")
            _integer(quote["output_minor_per_million"], "output price")
            _identifier(quote["source"], "price source")
        return rule


@dataclass(frozen=True)
class ApiBudgetConfig:
    project_id: str | None = None
    services: dict[str, dict[str, BudgetRule]] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, raw: object) -> ApiBudgetConfig:
        if not isinstance(raw, dict) or set(raw) - {"project_id", "services"}:
            raise ValueError("Invalid api_budgets table")
        project_id = raw.get("project_id")
        if project_id is not None:
            project_id = _identifier(project_id, "project_id")
        services_raw = raw.get("services", {})
        if not isinstance(services_raw, dict) or (services_raw and project_id is None):
            raise ValueError("API budget services require a project_id and a services table")
        services = {}
        for service, routes in services_raw.items():
            _identifier(service, "API budget service")
            if not isinstance(routes, dict) or set(routes) - _ROUTES:
                raise ValueError("API budget routes must be free, paid or local")
            services[service] = {}
            for route, rule in routes.items():
                if not isinstance(rule, dict):
                    raise ValueError("An API budget rule must be a table")
                services[service][route] = BudgetRule.from_dict(rule, route)
        return cls(project_id, services)

    def to_dict(self) -> dict:
        if self.project_id is None:
            return {}
        return {"project_id": self.project_id, "services": {
            service: {route: {key: value for key, value in asdict(rule).items() if value is not None and (key != "prices" or value)}
                      for route, rule in routes.items()}
            for service, routes in self.services.items()
        }}


@dataclass(frozen=True)
class BudgetScope:
    project: str
    service: str
    route: str

    def values(self) -> tuple[str, str, str]:
        if self.route not in _ROUTES:
            raise ValueError("Unknown API budget route")
        return _identifier(self.project, "project"), _identifier(self.service, "service"), self.route


class ApiBudgetLedger:
    def __init__(self, connect: Callable[[], sqlite3.Connection]):
        self._connect = connect

    def allocate(self, scope: BudgetScope, event_id: str, at: int, tokens: int, *,
                 expires_at: int | None = None) -> None:
        _integer(tokens, "tokens", minimum=1)
        if scope.route != "paid":
            raise ValueError("Token allocations require a paid route")
        if expires_at is not None:
            _integer(expires_at, "expires_at", minimum=_integer(at, "at") + 1)
        self._append(scope, event_id, at, {"kind": "allocation", "tokens": tokens, "expires_at": expires_at})

    def correct(self, scope: BudgetScope, event_id: str, at: int, allocation: str, tokens: int) -> None:
        _identifier(allocation, "allocation event ID")
        _integer(tokens, "correction tokens", minimum=1)
        self._append(scope, event_id, at, {"kind": "correction", "allocation": allocation, "tokens": tokens})

    def record_usage(self, scope: BudgetScope, event_id: str, at: int, *, run_id: str, attempt_id: str,
                     model: str, input_tokens: int | None, output_tokens: int | None,
                     estimated: bool = False) -> None:
        for label, amount in (("input_tokens", input_tokens), ("output_tokens", output_tokens)):
            if amount is not None:
                _integer(amount, label)
        if type(estimated) is not bool:
            raise ValueError("estimated must be a boolean")
        self._append(scope, event_id, at, {
            "kind": "usage", "run_id": _identifier(run_id, "run ID"),
            "attempt_id": _identifier(attempt_id, "attempt ID"), "model": _identifier(model, "model"),
            "input_tokens": input_tokens, "output_tokens": output_tokens, "estimated": estimated,
        })

    def _append(self, scope: BudgetScope, event_id: str, at: int, event: dict) -> None:
        key = (*scope.values(), _identifier(event_id, "event ID"))
        _integer(at, "at")
        payload = json.dumps(event, sort_keys=True)
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute(
                "SELECT recorded_at, payload FROM api_budget_events "
                "WHERE project=? AND service=? AND route=? AND event_id=?", key,
            ).fetchone()
            if existing is not None:
                if existing != (at, payload):
                    raise ValueError("API budget event ID already has different data")
                return
            if event["kind"] == "usage" and db.execute(
                "SELECT 1 FROM api_budget_events WHERE project=? AND service=? AND route=? "
                "AND json_extract(payload, '$.kind')='usage' "
                "AND json_extract(payload, '$.run_id')=? AND json_extract(payload, '$.attempt_id')=?",
                (*key[:3], event["run_id"], event["attempt_id"]),
            ).fetchone():
                raise ValueError("This API attempt is already recorded")
            if event["kind"] == "correction":
                rows = db.execute(
                    "SELECT event_id, recorded_at, payload FROM api_budget_events "
                    "WHERE project=? AND service=? AND route=?", key[:3],
                )
                allocated = 0
                corrected = 0
                for other_id, other_at, raw in rows:
                    other = json.loads(raw)
                    if other_id == event["allocation"] and other["kind"] == "allocation":
                        if other_at <= at and (other["expires_at"] is None or at < other["expires_at"]):
                            allocated = other["tokens"]
                    elif other["kind"] == "correction" and other["allocation"] == event["allocation"]:
                        corrected += other["tokens"]
                if event["tokens"] > allocated - corrected:
                    raise ValueError("Correction exceeds the referenced active token allocation")
            db.execute(
                "INSERT INTO api_budget_events(project, service, route, event_id, recorded_at, payload) "
                "VALUES (?, ?, ?, ?, ?, ?)", (*key, at, payload),
            )

    def reserve(
        self, scope: BudgetScope, at: int, rule: BudgetRule | None, *,
        input_tokens: int, output_tokens: int, model: str, run_id: str,
    ) -> tuple[str | None, str | None]:
        from uuid import uuid4

        key = scope.values()
        _integer(at, "at")
        _integer(input_tokens, "input_tokens")
        _integer(output_tokens, "output_tokens")
        if (rule is not None and not rule.enabled) or (scope.route == "paid" and rule is None):
            return None, "api_budget_route_disabled"
        pricing = None
        if rule is not None and rule.money_limit_minor is not None:
            quote = rule.prices.get(model)
            if quote is None:
                return None, "api_budget_price_unavailable"
            pricing = {**quote, "currency": rule.currency}
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if rule is not None and rule.mode == "period" and at < rule.period_start:
                return None, "api_budget_period_not_started"
            limited = rule is not None and rule.mode != "unlimited"
            summary = self._summary(db, scope, at, rule) if limited or pricing is not None else {}
            remaining = summary.get("remaining_tokens")
            if remaining is not None:
                held = db.execute(
                    "SELECT COALESCE(SUM(input_tokens + output_tokens), 0) FROM api_budget_reservations "
                    "WHERE project=? AND service=? AND route=?", key,
                ).fetchone()[0]
                if input_tokens + output_tokens > remaining - held:
                    return None, "api_budget_tokens_exhausted"
            if pricing is not None:
                # The numerator of minor currency units per million tokens avoids per-call rounding.
                if summary["unpriced_requests"] or any(
                    currency != rule.currency for currency in summary["cost_numerator_by_currency"]
                ):
                    return None, "api_budget_pricing_history_unavailable"
                pending = db.execute(
                    "SELECT input_tokens, output_tokens, pricing FROM api_budget_reservations "
                    "WHERE project=? AND service=? AND route=?", key,
                )
                held_cost = 0
                for pending_input, pending_output, pending_quote in pending:
                    if pending_quote is None:
                        return None, "api_budget_pricing_history_unavailable"
                    pending_price = json.loads(pending_quote)
                    if pending_price["currency"] != rule.currency:
                        return None, "api_budget_pricing_history_unavailable"
                    held_cost += self._cost_numerator(pending_price, pending_input, pending_output)
                spent = summary["cost_numerator_by_currency"].get(rule.currency, 0)
                if spent + held_cost + self._cost_numerator(pricing, input_tokens, output_tokens) > (
                    rule.money_limit_minor * 1_000_000
                ):
                    return None, "api_budget_money_exhausted"

            reservation = uuid4().hex
            db.execute(
                "INSERT INTO api_budget_reservations VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (reservation, *key, at, input_tokens, output_tokens, model, run_id,
                 json.dumps(pricing) if pricing is not None else None),
            )
            return reservation, None

    @staticmethod
    def _cost_numerator(pricing: dict, input_tokens: int, output_tokens: int) -> int:
        return (pricing["input_minor_per_million"] * input_tokens
                + pricing["output_minor_per_million"] * output_tokens)

    def settle(
        self, reservation: str, *, input_tokens: int | None = None,
        output_tokens: int | None = None, total_tokens: int | None = None, unsent: bool = False,
    ) -> None:
        for label, amount in (("input_tokens", input_tokens), ("output_tokens", output_tokens),
                              ("total_tokens", total_tokens)):
            if amount is not None:
                _integer(amount, label)
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT project, service, route, at, input_tokens, output_tokens, model, run_id, pricing "
                "FROM api_budget_reservations WHERE id=?", (reservation,),
            ).fetchone()
            if row is None:
                return
            project, service, route, at, estimate_in, estimate_out, model, run_id, quote = row
            if not unsent:
                estimated = input_tokens is None or output_tokens is None
                if estimated and total_tokens is not None:
                    if input_tokens is None and output_tokens is not None:
                        input_tokens = max(0, total_tokens - output_tokens)
                    elif output_tokens is None and input_tokens is not None:
                        output_tokens = max(0, total_tokens - input_tokens)
                    else:
                        input_tokens = min(total_tokens, estimate_in)
                        output_tokens = total_tokens - input_tokens
                measured_in = estimate_in if input_tokens is None else input_tokens
                measured_out = estimate_out if output_tokens is None else output_tokens
                event = {
                    "kind": "usage", "model": model, "run_id": run_id, "attempt_id": reservation,
                    "input_tokens": measured_in, "output_tokens": measured_out, "estimated": estimated,
                }
                if quote is not None:
                    price = json.loads(quote)
                    event["pricing"] = price
                    event["cost_numerator"] = self._cost_numerator(price, measured_in, measured_out)
                payload = json.dumps(event, sort_keys=True)
                db.execute(
                    "INSERT INTO api_budget_events(project, service, route, event_id, recorded_at, payload) "
                    "VALUES (?, ?, ?, ?, ?, ?)", (project, service, route, reservation, at, payload),
                )
            db.execute("DELETE FROM api_budget_reservations WHERE id=?", (reservation,))

    def scopes(self, project: str) -> list[tuple[str, str]]:
        with closing(self._connect()) as db:
            return db.execute(
                "SELECT service, route FROM api_budget_events WHERE project=? "
                "UNION SELECT service, route FROM api_budget_reservations WHERE project=?",
                (project, project),
            ).fetchall()

    def pending(self, scope: BudgetScope) -> list[dict]:
        with closing(self._connect()) as db:
            db.row_factory = sqlite3.Row
            return [dict(row) for row in db.execute(
                "SELECT id, at, input_tokens, output_tokens, model, run_id "
                "FROM api_budget_reservations WHERE project=? AND service=? AND route=? ORDER BY at, id",
                scope.values(),
            )]

    def summary(self, scope: BudgetScope, at: int, rule: BudgetRule | None = None) -> dict:
        _integer(at, "at")
        with closing(self._connect()) as db, db:
            db.execute("BEGIN")
            report = self._summary(db, scope, at, rule)
            reserved = db.execute(
                "SELECT COALESCE(SUM(input_tokens + output_tokens), 0) FROM api_budget_reservations "
                "WHERE project=? AND service=? AND route=? AND at<=?",
                (*scope.values(), at),
            ).fetchone()[0]
            remaining = report["remaining_tokens"]
            return {**report, "reserved_tokens": reserved,
                    "available_tokens": None if remaining is None else remaining - reserved}

    @staticmethod
    def _summary(db: sqlite3.Connection, scope: BudgetScope, at: int, rule: BudgetRule | None) -> dict:
        rows = db.execute(
            "SELECT event_id, recorded_at, payload FROM api_budget_events "
            "WHERE project=? AND service=? AND route=? AND recorded_at<=? ORDER BY recorded_at, sequence",
            (*scope.values(), at),
        ).fetchall()

        start = end = limit = None
        if rule is not None and rule.mode == "period":
            anchor, seconds = rule.period_start, rule.period_seconds
            if at >= anchor:
                start = anchor + (at - anchor) // seconds * seconds
                end = start + seconds
                limit = rule.token_limit
            else:
                start = end = anchor
                limit = 0

        requests = inputs = outputs = uncertain = debt = unpriced = 0
        costs: dict[str, int] = {}
        allocated = 0
        price_sources: set[str] = set()
        lots: dict[str, tuple[int | None, int]] = {}

        def debit(tokens: int) -> int:
            for event_id in sorted(lots, key=lambda key: lots[key][0] or 2**63):
                expires, available = lots[event_id]
                used = min(tokens, available)
                lots[event_id] = expires, available - used
                tokens -= used
                if tokens == 0:
                    break
            return tokens

        for event_id, when, payload in rows:
            lots = {key: lot for key, lot in lots.items() if lot[0] is None or when < lot[0]}
            event = json.loads(payload)
            if event["kind"] == "allocation":
                allocated += event["tokens"]
                lots[event_id] = event["expires_at"], event["tokens"]
                debt = debit(debt)
            elif event["kind"] == "correction":
                allocated -= event["tokens"]
                expires, remaining = lots[event["allocation"]]
                reduction = min(remaining, event["tokens"])
                lots[event["allocation"]] = expires, remaining - reduction
                debt += debit(event["tokens"] - reduction)
            else:
                input_tokens = event["input_tokens"]
                output_tokens = event["output_tokens"]
                debt += debit((input_tokens or 0) + (output_tokens or 0))
                if start is None or when >= start:
                    requests += 1
                    inputs += input_tokens or 0
                    outputs += output_tokens or 0
                    uncertain += int(event["estimated"] or input_tokens is None or output_tokens is None)
                    if price := event.get("pricing"):
                        price_sources.add(price["source"])
                        currency = price["currency"]
                        costs[currency] = costs.get(currency, 0) + event["cost_numerator"]
                    else:
                        unpriced += 1
        remaining = None
        if limit is not None:
            remaining = limit - inputs - outputs
        elif scope.route == "paid" and (rule is None or rule.mode == "balance"):
            remaining = sum(tokens for expires, tokens in lots.values() if expires is None or at < expires) - debt
        return {"requests": requests, "input_tokens": inputs, "output_tokens": outputs,
                "uncertain_requests": uncertain, "remaining_tokens": remaining,
                "period_start": start, "period_end": end,
                "granted_tokens": limit if limit is not None else (allocated if remaining is not None else None),
                "price_sources": sorted(price_sources),
                "cost_numerator_by_currency": costs, "unpriced_requests": unpriced}
