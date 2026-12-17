"""Run scripted provider chains through an isolated ModelRouter on a virtual clock."""

from __future__ import annotations

import io
import json
from collections import deque
from dataclasses import dataclass
from email.message import Message
from random import Random
from typing import Any
from urllib.error import HTTPError

from .observability import capture_routing_trace, end_request, start_request
from .provider_error_policy import ProviderErrorPolicy, _validate_provider_error_template
from .providers.openai_compat import ProviderCancelledError, ProviderEndpoint
from .rate_limits import RateLimitConfig
from .router import ModelRouter, ProvidersUnavailableError

MAX_SCENARIO_BYTES = 1024 * 1024
_MAX_VIRTUAL_SECONDS = 7 * 24 * 3600
_DEFAULT_EPOCH = 1_767_225_600  # 2026-01-01 UTC
_EVENTS = {
    "circuit_open", "provider_cooldown_skip", "provider_rate_limit_skip",
    "provider_rate_limit_wait", "provider_error_non_cooldown", "routing_stopped", "budget_exceeded",
}


@dataclass
class VirtualClock:
    epoch: float
    elapsed: float = 0.0

    def monotonic(self) -> float:
        return self.elapsed

    def perf_counter(self) -> float:
        return self.elapsed

    def time(self) -> float:
        return self.epoch + self.elapsed

    def sleep(self, seconds: float) -> None:
        self.elapsed += seconds
        if self.elapsed > _MAX_VIRTUAL_SECONDS:
            raise ValueError("Scenario exceeds the virtual time limit")


@dataclass(frozen=True)
class ScriptedResponse:
    status: int
    headers: dict[str, str]
    body: bytes
    elapsed: float


class ScriptExhausted(ProviderCancelledError):
    """Stop when the router requests an unscripted response."""


class ScriptedRouter(ModelRouter):
    def __init__(self, chains, responses, clock, **kwargs):
        self._responses = responses
        self.attempts: list[dict[str, Any]] = []
        super().__init__(chains, clock=clock, rng=Random(0), model_policy="off", load_dotenv=False, **kwargs)

    def _model_digest(self, ep: ProviderEndpoint) -> str:
        # Model identity in a scenario is fully specified by the fixture.
        return ""

    def _call_provider(self, ep, api_key, messages, temperature, *, on_text_delta=None, cancel_event=None):
        queue = self._responses[ep.name]
        if not queue:
            raise ScriptExhausted(f"No scripted response remains for provider {ep.name!r}")
        response = queue.popleft()
        attempt = {
            "provider": ep.name, "model": ep.model, "http_status": response.status,
            "started_at": self._clock.monotonic(),
        }
        try:
            self._clock.sleep(response.elapsed)
        except ValueError as exc:
            raise ScriptExhausted(str(exc)) from exc
        attempt["completed_at"] = self._clock.monotonic()
        self.attempts.append(attempt)
        if response.status >= 400:
            headers = Message()
            for name, value in response.headers.items():
                headers[name] = value
            raise HTTPError(ep.base_url, response.status, "Scripted response", headers, io.BytesIO(response.body))
        return ("Scripted completion", None, "stop", response.status, response.headers)


def _number(value: Any, label: str, maximum: float) -> float:
    if type(value) not in (int, float) or not 0 <= value <= maximum:
        raise ValueError(f"{label} must be a number between 0 and {maximum}")
    return float(value)


def _delay(data: dict[str, Any], key: str) -> float:
    return _number(data.get(key, 0), key, _MAX_VIRTUAL_SECONDS)


def _object(value: Any, label: str) -> dict:
    if not isinstance(value, dict):
        raise ValueError(f"{label} must be an object")
    return value


def _identifier(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > 120 or not value.isprintable():
        raise ValueError(f"{label} must be a non-empty printable string of at most 120 characters")
    return value


def _prepare_response(raw: Any) -> ScriptedResponse:
    response = _object(raw, "Response")
    status = response.get("status")
    if type(status) is not int or not (200 <= status < 300 or 400 <= status < 600):
        raise ValueError("Response status must be a 2xx, 4xx or 5xx HTTP status")
    headers = _object(response.get("headers", {}), "Response headers")
    if len(headers) > 50 or not all(isinstance(value, str) for value in headers.values()):
        raise ValueError("Expected at most 50 string response headers")
    body = response.get("body", {})
    if not isinstance(body, (dict, str)):
        raise ValueError("Response body must be an object or string")
    body = body if isinstance(body, str) else json.dumps(body, allow_nan=False)
    return ScriptedResponse(status, headers, body.encode(), _delay(response, "elapsed_seconds"))


def _providers(raw: Any) -> tuple[dict[str, ProviderEndpoint], dict[str, deque[ScriptedResponse]]]:
    definitions = _object(raw, "Providers")
    if not 1 <= len(definitions) <= 16:
        raise ValueError("A scenario needs between 1 and 16 providers")
    endpoints = {}
    responses = {}
    for index, (name, definition) in enumerate(definitions.items(), 1):
        _identifier(name, "Provider name")
        config = _object(definition, "Provider")
        script = config.get("responses")
        if not isinstance(script, list) or len(script) > 128:
            raise ValueError(f"Provider {name!r} needs a response array of at most 128 entries")
        responses[name] = deque(_prepare_response(event) for event in script)
        policy = config.get("error_policy")
        if policy is not None:
            data = _validate_provider_error_template(_object(policy, "Error policy"))
            policy = ProviderErrorPolicy("scenario", name, data)
        endpoints[name] = ProviderEndpoint(
            name, f"https://provider-{index}.invalid/v1",
            _identifier(config.get("model", "scripted"), "Model"),
            error_policy=policy,
        )
    return endpoints, responses


def simulate_routing(raw: Any) -> dict[str, Any]:
    scenario = _object(raw, "Scenario")
    endpoints, queues = _providers(scenario.get("providers"))
    chains = {}
    for role, chain in _object(scenario.get("chains"), "Chains").items():
        _identifier(role, "Role")
        if not isinstance(chain, list) or not chain or any(
            not isinstance(name, str) or name not in endpoints for name in chain
        ):
            raise ValueError(f"Role {role!r} needs a chain of declared providers")
        if len(set(chain)) != len(chain):
            raise ValueError(f"Role {role!r} contains a duplicate provider")
        chains[role] = [endpoints[name] for name in chain]
    requests = scenario.get("requests")
    if not isinstance(requests, list) or not 1 <= len(requests) <= 64:
        raise ValueError("A scenario needs between 1 and 64 requests")

    rate_limits = _object(scenario.get("rate_limits", {}), "Rate limits")
    if set(rate_limits) - {"enabled", "max_wait_seconds", "max_retries"}:
        raise ValueError("Only enabled, max_wait_seconds and max_retries are supported in simulated rate limits")
    limits = RateLimitConfig.from_dict({"enabled": True, **rate_limits})
    if limits.max_retries > 10 or limits.max_wait_seconds > _MAX_VIRTUAL_SECONDS:
        raise ValueError("Too many retries or excessive wait budget")
    cooldown = _number(scenario.get("cooldown_seconds", 10), "Cooldown", _MAX_VIRTUAL_SECONDS)
    cap = _number(scenario.get("max_cooldown_seconds", 300), "Maximum cooldown", _MAX_VIRTUAL_SECONDS)
    if cooldown < 1 or cap < cooldown or int(cap) != cap or int(cooldown) != cooldown:
        raise ValueError("Cooldowns must be whole seconds, with 1 <= cooldown <= maximum cooldown")
    clock = VirtualClock(_number(scenario.get("epoch", _DEFAULT_EPOCH), "Epoch", 253_402_300_799))
    router = ScriptedRouter(
        chains, queues, clock, cooldown_seconds=int(cooldown), max_cooldown_seconds=int(cap),
        rate_limits=limits,
    )
    reports = []
    timeline = []

    def capture(event: dict[str, Any]) -> None:
        kind = event.get("event")
        if kind in _EVENTS:
            timeline.append({
                "at": clock.monotonic(),
                **{key: event[key] for key in (
                    "event", "provider", "model", "error_code", "reason",
                    "cooldown_seconds", "wait_seconds", "retry", "limit", "count",
                ) if key in event},
            })
        elif kind is None and "attempt" in event and router.attempts:
            attempt = router.attempts[-1]
            attempt.update(outcome=event["outcome"], error_code=event["error_code"])
            if rule := event["meta"].get("error_rule"):
                attempt["rule_id"] = rule

    with capture_routing_trace(capture):
        for index, raw_request in enumerate(requests, 1):
            request = _object(raw_request, "Request")
            role = request.get("role", "coder")
            if not isinstance(role, str) or role not in chains:
                raise ValueError(f"Unknown scenario role: {role!r}")
            expected = None
            if "expect" in request:
                expected = _object(request["expect"], "Expected result")
                if not expected or set(expected) - {"provider", "outcome"}:
                    raise ValueError("Expect may specify provider and outcome")
                expected_provider = expected.get("provider")
                if expected_provider is not None and (
                    not isinstance(expected_provider, str) or expected_provider not in endpoints
                ):
                    raise ValueError("Expected provider must be declared or null")
                if "outcome" in expected and expected["outcome"] not in ("success", "failed", "unavailable"):
                    raise ValueError("Expected outcome must be success, failed or unavailable")
            clock.sleep(_delay(request, "advance_seconds"))
            start = clock.monotonic()
            router.attempts = []
            timeline.clear()
            provider = None
            start_request(f"simulation-{index}")
            try:
                reply = router.complete_messages(role, [{"role": "user", "content": "Scripted simulation"}])
                provider = reply.provider_used
                outcome = "success"
            except ScriptExhausted as exc:
                raise ValueError(str(exc)) from exc
            except ProvidersUnavailableError:
                outcome = "unavailable"
            except RuntimeError as exc:
                if not hasattr(exc, "router_errors") and not any(
                    event["event"] == "budget_exceeded" for event in timeline
                ):
                    raise
                outcome = "failed"
            finally:
                end_request()
            report = {
                "index": index, "role": role, "started_at": start, "completed_at": clock.monotonic(),
                "provider": provider, "outcome": outcome, "attempts": router.attempts,
                "events": list(timeline),
            }
            if expected is not None:
                report["expected"] = expected
                report["passed"] = all(report[key] == value for key, value in expected.items())
            reports.append(report)

    return {
        "elapsed_seconds": clock.monotonic(), "requests": reports,
        "unused_responses": {name: len(queue) for name, queue in queues.items()},
        "passed": all(report.get("passed", True) for report in reports),
    }
