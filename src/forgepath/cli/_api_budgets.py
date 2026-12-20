from __future__ import annotations

import json
import sqlite3
import sys
import time
from uuid import uuid4

from forgepath.core.api_budgets import BudgetScope
from forgepath.core.config import AgentConfig, resolve_config_path
from forgepath.core.state_db import StateDB

from ._helpers import eprint, print_json


def add_budget_parser(subparsers):
    parser = subparsers.add_parser("api-budgets", help="Read or allocate project API budgets as JSON")
    parser.add_argument("action", choices=("report", "allocate"))
    parser.add_argument("--repo", required=True)
    parser.add_argument("--config")
    parser.set_defaults(func=_run)


def _run(args) -> int:
    try:
        path = resolve_config_path(args.config, repo_path=args.repo).path
        config = AgentConfig.load(path, read_dotenv=False)
        budgets = config.api_budgets
        if budgets.project_id is None:
            raise ValueError("Set api_budgets.project_id in the project configuration.")
        if not config.state_db_path:
            raise ValueError("Enable agent.state_db in the project configuration.")
        db = StateDB(config.state_db_path)
        ledger = db.api_budgets
        now = int(time.time())
        if args.action == "allocate":
            request = json.load(sys.stdin)
            if request["project_id"] != budgets.project_id:
                raise ValueError("The budget project changed. Refresh the report before allocating tokens.")
            service = request["service"]
            rule = budgets.services.get(service, {}).get("paid")
            if rule is None or rule.mode != "balance" or not rule.enabled:
                raise ValueError("An enabled paid balance rule is required.")
            event_id = uuid4().hex
            ledger.allocate(BudgetScope(budgets.project_id, service, "paid"), event_id, now,
                            request["tokens"], expires_at=request.get("expires_at"))
            print_json({"event_id": event_id})
            return 0
        rules = {(service, route): rule for service, routes in budgets.services.items()
                 for route, rule in routes.items()}
        profiles = {**config.providers, **config.nodes}
        configured = {(name, profile.tier) for name, profile in profiles.items()
                      if profile.tier in ("free", "paid", "local")}
        scopes = sorted(set(rules) | set(ledger.scopes(budgets.project_id)) | configured)
        cooldowns = {}
        for health in db.load_provider_health():
            profile = profiles.get(health.provider)
            if profile and health.open_until > now:
                cooldowns.setdefault((health.provider, profile.tier), []).append({
                    "model": health.model, "until": health.open_until, "reason": health.last_error_code,
                })
        for health in db.load_node_health():
            node = config.nodes.get(health.name)
            if node and health.open_until > now:
                cooldowns.setdefault((health.name, node.tier), []).append({
                    "model": None, "until": health.open_until, "reason": "node_cooldown",
                })
        report = []
        for service, route in scopes:
            rule = rules.get((service, route))
            row = ledger.summary(BudgetScope(budgets.project_id, service, route), now, rule)
            report.append({
                "service": service, "route": route,
                "enabled": rule.enabled if rule else route != "paid",
                "mode": rule.mode if rule else ("balance" if route == "paid" else "unlimited"),
                "token_limit": rule.token_limit if rule else None,
                "money_limit_minor": rule.money_limit_minor if rule else None,
                "currency": rule.currency if rule else None,
                "cooldowns": cooldowns.get((service, route), []),
                **row,
            })
        print_json({"project_id": budgets.project_id, "as_of": now, "routes": report})
        return 0
    except (OSError, sqlite3.Error, ValueError, TypeError, KeyError) as error:
        eprint(str(error))
        return 2
