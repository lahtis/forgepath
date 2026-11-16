from __future__ import annotations

import os
import random
import time
import urllib.error
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from .config import AgentConfig
from .errors import ErrorParser, OPENAI_COMPATIBLE, PROVIDER_CONFIGS
from .observability import record_event, trace_span
from .providers.openai_compat import ProviderEndpoint, post_chat_completion


@dataclass
class ChatResponse:
    content: str
    provider_used: str
    model_used: str


@dataclass
class ProviderHealth:
    failures: int = 0
    open_until: float = 0.0
    half_open: bool = False
    last_error_code: str | None = None
    cooldown_level: int = 0


def _provider_config_for_endpoint(ep: ProviderEndpoint):
    name = (ep.name or "").lower()
    base = (ep.base_url or "").lower()
    host = ""
    try:
        host = (urlsplit(ep.base_url).hostname or "").lower()
    except Exception:
        host = ""
    for key, cfg in PROVIDER_CONFIGS.items():
        if key in name or key in base or (host and key in host):
            return cfg
    if "ollama" in name or "11434" in base or host in {"localhost", "127.0.0.1", "::1"}:
        return PROVIDER_CONFIGS.get("ollama", OPENAI_COMPATIBLE)
    if "openrouter" in name or "openrouter.ai" in base or "openrouter" in host:
        return PROVIDER_CONFIGS.get("openrouter", OPENAI_COMPATIBLE)
    return OPENAI_COMPATIBLE


class ModelRouter:
    def __init__(
        self,
        role_chains: dict[str, list[ProviderEndpoint]],
        cooldown_seconds: int = 900,
        max_cooldown_seconds: int | None = None,
    ):
        self.role_chains = role_chains
        self.cooldown_seconds = max(1, int(cooldown_seconds))
        self.max_cooldown_seconds = max_cooldown_seconds or max(self.cooldown_seconds * 8, 3600)
        self._health: dict[tuple[str, str], ProviderHealth] = {}
        # legacy compatibility for tests/introspection
        self._cooldowns: dict[tuple[str, str], float] = {}

    @classmethod
    def from_config(cls, config: AgentConfig) -> "ModelRouter":
        providers = {
            name: ProviderEndpoint(
                name=p.name,
                base_url=p.base_url,
                model=p.model,
                api_key_env=p.api_key_env,
                timeout=p.timeout,
            )
            for name, p in config.providers.items()
        }
        role_chains: dict[str, list[ProviderEndpoint]] = {}
        for role, chain in config.role_chains.items():
            role_chains[role] = [providers[name] for name in chain]
        return cls(role_chains=role_chains, cooldown_seconds=config.cooldown_seconds)

    def _key(self, ep: ProviderEndpoint) -> tuple[str, str]:
        return (ep.name, ep.model)

    def _get_health(self, ep: ProviderEndpoint) -> ProviderHealth:
        key = self._key(ep)
        h = self._health.get(key)
        if h is None:
            h = ProviderHealth()
            self._health[key] = h
        return h

    def _sync_legacy_cooldown(self, ep: ProviderEndpoint) -> None:
        h = self._get_health(ep)
        key = self._key(ep)
        if time.monotonic() < h.open_until:
            self._cooldowns[key] = h.open_until
        else:
            self._cooldowns.pop(key, None)

    def _is_on_cooldown(self, ep: ProviderEndpoint) -> bool:
        h = self._get_health(ep)
        now = time.monotonic()
        if now < h.open_until:
            self._sync_legacy_cooldown(ep)
            return True
        # cooldown expired: allow one half-open trial
        if h.open_until > 0 and now >= h.open_until:
            h.half_open = True
            h.open_until = 0.0
            self._cooldowns.pop(self._key(ep), None)
            return False
        self._cooldowns.pop(self._key(ep), None)
        return False

    def _compute_cooldown(self, h: ProviderHealth, norm, exc: Exception) -> float:
        code = getattr(norm, "code", "") or ""
        status = getattr(norm, "http_status", None)
        # Non-transient/config/request errors: do not apply long exponential cooldown
        if isinstance(exc, urllib.error.HTTPError) and exc.code in {400, 401, 403, 404}:
            return 0.0
        if status in {400, 401, 403, 404}:
            return 0.0
        if code in {"AUTHENTICATION_ERROR", "PERMISSION_DENIED", "INVALID_REQUEST", "NOT_FOUND"}:
            return 0.0
        # Rate limit: prefer shorter bounded cooldown unless repeated; use base
        base = float(self.cooldown_seconds)
        if status == 429 or code == "RATE_LIMIT_EXCEEDED":
            base = max(30.0, min(base, 300.0))
        # connection resets/timeouts may use base; transient server errors exponential
        level = max(1, h.cooldown_level + 1)
        exp = base * (2 ** max(0, level - 1))
        cooldown = min(exp, float(self.max_cooldown_seconds))
        jitter = random.uniform(0.8, 1.2)
        return max(1.0, cooldown * jitter)

    def _mark_success(self, ep: ProviderEndpoint) -> None:
        h = self._get_health(ep)
        h.failures = 0
        h.cooldown_level = 0
        h.open_until = 0.0
        h.half_open = False
        h.last_error_code = None
        self._sync_legacy_cooldown(ep)

    def _mark_failure(self, ep: ProviderEndpoint, norm, exc: Exception) -> None:
        h = self._get_health(ep)
        h.failures += 1
        h.last_error_code = getattr(norm, "code", None)
        cooldown = self._compute_cooldown(h, norm, exc)
        if cooldown > 0:
            h.cooldown_level = min(h.cooldown_level + 1, 10)
            h.open_until = time.monotonic() + cooldown
            h.half_open = False
            record_event(
                "circuit_open",
                provider=ep.name,
                model=ep.model,
                cooldown_seconds=round(cooldown, 2),
                failures=h.failures,
                error_code=h.last_error_code,
            )
        else:
            # config/request-like errors: don't block provider for long; keep available
            h.open_until = 0.0
            h.half_open = False
            record_event(
                "provider_error_non_cooldown",
                provider=ep.name,
                model=ep.model,
                failures=h.failures,
                error_code=h.last_error_code,
            )
        self._sync_legacy_cooldown(ep)

    # compatibility with old behavior/tests
    def _set_cooldown(self, ep: ProviderEndpoint) -> None:
        h = self._get_health(ep)
        h.cooldown_level = max(1, h.cooldown_level)
        h.open_until = time.monotonic() + float(self.cooldown_seconds)
        h.half_open = False
        self._sync_legacy_cooldown(ep)

    def _normalize_error(self, ep: ProviderEndpoint, exc: Exception):
        parser = ErrorParser(provider=ep.name, config=_provider_config_for_endpoint(ep))
        http_status = exc.code if isinstance(exc, urllib.error.HTTPError) else getattr(exc, "status_code", None)
        norm = parser.parse(exception=exc, http_status=http_status)
        if norm is not None:
            return norm
        return parser._build_error(
            "UNKNOWN_ERROR",
            message=str(exc) or None,
            http_status=http_status if isinstance(http_status, int) else None,
            provider_code=None,
            details={"exception_type": type(exc).__name__},
        )

    @staticmethod
    def _should_cooldown(norm, exc: Exception) -> bool:
        if isinstance(exc, urllib.error.HTTPError) and (exc.code == 429 or exc.code >= 500):
            return True
        status = norm.http_status
        if status == 429 or (isinstance(status, int) and status >= 500):
            return True
        return norm.code in {"RATE_LIMIT_EXCEEDED", "SERVICE_UNAVAILABLE", "TIMEOUT"} or getattr(norm, "temporary", False)

    def _format_error(self, ep: ProviderEndpoint, norm) -> str:
        parts = [f"{ep.name}/{ep.model}", getattr(norm, "code", "UNKNOWN_ERROR")]
        if getattr(norm, "http_status", None) is not None:
            parts.append(f"HTTP {norm.http_status}")
        if getattr(norm, "provider_code", None) is not None:
            parts.append(f"provider_code={norm.provider_code}")
        if getattr(norm, "message", None):
            msg = str(norm.message).replace("\n", " ")[:200]
            parts.append(msg)
        return ": ".join(parts[:2]) + (" " + " ".join(parts[2:]) if len(parts) > 2 else "")

    def complete(self, role: str, system_prompt: str, user_prompt: str, temperature: float = 0.1) -> ChatResponse:
        return self.complete_messages(
            role=role,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=temperature,
        )

    def complete_messages(self, role: str, messages: list[dict], temperature: float = 0.1) -> ChatResponse:
        candidates = self.role_chains.get(role)
        if not candidates:
            raise ValueError(f"Tuntematon rooli: {role}")

        errors: list[str] = []
        attempt_no = 0

        for ep in candidates:
            if self._is_on_cooldown(ep):
                errors.append(f"{ep.name}/{ep.model}: jäähyllä (cooldown)")
                record_event("provider_cooldown_skip", role=role, provider=ep.name, model=ep.model)
                continue

            api_key = "ollama"
            if ep.api_key_env:
                api_key = os.environ.get(ep.api_key_env, "")
                if not api_key:
                    errors.append(f"{ep.name}: ympäristömuuttuja {ep.api_key_env} puuttuu")
                    continue

            attempt_no += 1
            with trace_span(role=role, provider=ep.name, model=ep.model, attempt=attempt_no) as span:
                try:
                    try:
                        content = post_chat_completion(
                            ep=ep,
                            api_key=api_key,
                            messages=messages,
                            temperature=temperature,
                        )
                    except TypeError as te:
                        # Backward compatibility for mocks/functions expecting (system_prompt, user_prompt)
                        if "messages" not in str(te):
                            raise
                        system_prompt = ""
                        user_prompt = ""
                        for msg in messages:
                            mrole = msg.get("role")
                            if mrole == "system" and not system_prompt:
                                system_prompt = str(msg.get("content", ""))
                            elif mrole == "user":
                                user_prompt = str(msg.get("content", ""))
                        content = post_chat_completion(
                            ep=ep,
                            api_key=api_key,
                            system_prompt=system_prompt,
                            user_prompt=user_prompt,
                            temperature=temperature,
                        )
                    self._mark_success(ep)
                    span.record.outcome = "success"
                    return ChatResponse(content=content, provider_used=ep.name, model_used=ep.model)
                except Exception as e:
                    norm = self._normalize_error(ep, e)
                    formatted = self._format_error(ep, norm)
                    errors.append(formatted)
                    # decide cooldown/failover behavior
                    if self._should_cooldown(norm, e) or isinstance(exc := e, Exception):
                        # _mark_failure applies policy (incl. non-cooldown for 4xx config/request)
                        self._mark_failure(ep, norm, e)
                    span.set_error(
                        error_type=type(e).__name__,
                        error_code=getattr(norm, "code", None),
                        http_status=getattr(norm, "http_status", None),
                        outcome="failover",
                    )

        raise RuntimeError(
            f"Kaikki roolin '{role}' mallit epäonnistuivat:\n  - " + "\n  - ".join(errors)
        )
