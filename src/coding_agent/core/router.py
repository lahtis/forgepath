from __future__ import annotations

import os
import random
import time
import urllib.error
from dataclasses import dataclass
from urllib.parse import urlsplit

from .config import AgentConfig
from .errors import ErrorParser, OPENAI_COMPATIBLE, PROVIDER_CONFIGS
from .observability import get_current_trace, record_event, trace_span
from .pool import NodePool, nodes_from_config, pool_config_from_dict
from .providers.openai_compat import ProviderEndpoint, post_chat_completion

try:
    from .providers.openai_compat import post_chat_completion_result  # type: ignore
except Exception:  # pragma: no cover
    post_chat_completion_result = None  # type: ignore


@dataclass
class ChatResponse:
    content: str
    provider_used: str
    model_used: str


@dataclass
class RoleHint:
    """Role-specific provider/model preferences for a single router call."""
    role: str
    model: str | None = None
    provider: str | None = None
    temperature: float | None = None
    prefer_tags: list[str] | tuple[str, ...] | set[str] | frozenset[str] | None = None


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
        max_llm_calls_per_run: int = 40,
        provider_endpoints: dict[str, ProviderEndpoint] | None = None,
        node_pool: NodePool | None = None,
    ):
        self.role_chains = role_chains
        self.cooldown_seconds = max(1, int(cooldown_seconds))
        self.max_cooldown_seconds = max_cooldown_seconds or max(self.cooldown_seconds * 8, 3600)
        self.max_llm_calls_per_run = max(1, int(max_llm_calls_per_run))
        self.provider_endpoints = dict(provider_endpoints or {})
        self.node_pool = node_pool
        self._health: dict[tuple[str, str], ProviderHealth] = {}
        # legacy compatibility for tests/introspection
        self._cooldowns: dict[tuple[str, str], float] = {}
        self._run_call_counts: dict[str, int] = {}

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
        node_pool = None
        try:
            cfg_nodes = getattr(config, "nodes", {}) or {}
            if cfg_nodes:
                nodes_raw = {name: (n.to_dict() if hasattr(n, "to_dict") else n) for name, n in cfg_nodes.items()}
                pool_raw = config.pool.to_dict() if hasattr(getattr(config, "pool", None), "to_dict") else (getattr(config, "pool", {}) or {})
                node_pool = NodePool(nodes=nodes_from_config(nodes_raw), config=pool_config_from_dict(pool_raw))
        except Exception:
            node_pool = None

        return cls(
            role_chains=role_chains,
            cooldown_seconds=config.cooldown_seconds,
            max_cooldown_seconds=getattr(config, "max_cooldown_seconds", None),
            max_llm_calls_per_run=getattr(config, "max_llm_calls_per_run", 40),
            provider_endpoints=providers,
            node_pool=node_pool,
        )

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

    def _check_and_inc_run_budget(self) -> None:
        ctx = get_current_trace()
        if not ctx:
            return
        rid = ctx.request_id
        count = self._run_call_counts.get(rid, 0) + 1
        self._run_call_counts[rid] = count
        # simple cap to avoid unbounded growth if many traces are created
        if len(self._run_call_counts) > 1000:
            for k in list(self._run_call_counts.keys())[:200]:
                if k != rid:
                    self._run_call_counts.pop(k, None)
        if count > self.max_llm_calls_per_run:
            record_event("budget_exceeded", request_id=rid, limit=self.max_llm_calls_per_run, count=count)
            raise RuntimeError(
                f"LLM call budget exceeded for request ({count} > {self.max_llm_calls_per_run})"
            )

    def _call_provider(self, ep: ProviderEndpoint, api_key: str, messages: list[dict], temperature: float):
        """Return (content, usage_dict_or_none). Supports legacy monkeypatches of post_chat_completion."""
        try:
            out = post_chat_completion(ep=ep, api_key=api_key, messages=messages, temperature=temperature)
        except TypeError as te:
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
            out = post_chat_completion(
                ep=ep,
                api_key=api_key,
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                temperature=temperature,
            )

        if hasattr(out, "content"):
            usage = getattr(out, "usage", None)
            return getattr(out, "content"), usage if isinstance(usage, dict) else None
        if isinstance(out, tuple) and len(out) >= 1:
            usage = out[1] if len(out) > 1 and isinstance(out[1], dict) else None
            return out[0], usage
        return out, None

    def _resolve_role_specific_endpoint(self, role: str, hint: RoleHint) -> ProviderEndpoint | None:
        if not hint or (not hint.provider and not hint.model):
            return None
        # Explicit provider takes precedence
        if hint.provider:
            ep = self.provider_endpoints.get(hint.provider)
            if ep is None:
                return None
            if hint.model and hint.model != ep.model:
                ep = ProviderEndpoint(
                    name=ep.name,
                    base_url=ep.base_url,
                    model=hint.model,
                    api_key_env=ep.api_key_env,
                    timeout=ep.timeout,
                )
            return ep
        # Model-only hint: prefer matching endpoint in role chain
        if hint.model:
            for ep in self.role_chains.get(role, []) or []:
                if ep.model == hint.model:
                    return ep
        return None

    def complete(
        self,
        role: str,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.1,
        role_hint: "RoleHint | None" = None,
    ) -> ChatResponse:
        return self.complete_messages(
            role=role,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=temperature,
            role_hint=role_hint,
        )

    def complete_messages(
        self,
        role: str,
        messages: list[dict],
        temperature: float = 0.1,
        role_hint: "RoleHint | None" = None,
    ) -> ChatResponse:
        candidates = self.role_chains.get(role)
        if not candidates:
            raise ValueError(f"Tuntematon rooli: {role}")

        errors: list[str] = []
        attempt_no = 0
        effective_temperature = temperature
        if role_hint and role_hint.temperature is not None:
            effective_temperature = float(role_hint.temperature)

        def _attempt(ep: ProviderEndpoint, selection_path: str, *, pool_slot=None, node_name: str | None = None) -> ChatResponse | None:
            nonlocal attempt_no
            if self._is_on_cooldown(ep):
                errors.append(f"{ep.name}/{ep.model}: jäähyllä (cooldown)")
                record_event(
                    "provider_cooldown_skip",
                    role=role,
                    provider=ep.name,
                    model=ep.model,
                    selection_path=selection_path,
                    node=node_name,
                )
                if pool_slot is not None and self.node_pool is not None:
                    # do not count as pool failure; capacity released, health unchanged
                    self.node_pool.release(pool_slot)
                return None

            api_key = "ollama"
            if ep.api_key_env:
                api_key = os.environ.get(ep.api_key_env, "")
                if not api_key:
                    errors.append(f"{ep.name}: ympäristömuuttuja {ep.api_key_env} puuttuu")
                    if pool_slot is not None and self.node_pool is not None:
                        self.node_pool.release(pool_slot)
                    return None

            self._check_and_inc_run_budget()
            attempt_no += 1
            start_perf = time.perf_counter()
            with trace_span(
                role=role,
                provider=ep.name,
                model=ep.model,
                attempt=attempt_no,
                selection_path=selection_path,
                node=node_name,
            ) as span:
                try:
                    content, usage = self._call_provider(ep, api_key, messages, effective_temperature)
                    if isinstance(usage, dict):
                        in_t = usage.get("prompt_tokens") or usage.get("input_tokens")
                        out_t = usage.get("completion_tokens") or usage.get("output_tokens")
                        span.set_usage(
                            input_tokens=int(in_t) if isinstance(in_t, (int, float)) else None,
                            output_tokens=int(out_t) if isinstance(out_t, (int, float)) else None,
                        )
                    latency_ms = (time.perf_counter() - start_perf) * 1000.0
                    self._mark_success(ep)
                    if pool_slot is not None and self.node_pool is not None:
                        self.node_pool.record_success(pool_slot, latency_ms=latency_ms)
                        self.node_pool.release(pool_slot)
                    span.record.outcome = "success"
                    return ChatResponse(content=str(content), provider_used=ep.name, model_used=ep.model)
                except Exception as e:
                    norm = self._normalize_error(ep, e)
                    formatted = self._format_error(ep, norm)
                    errors.append(formatted)
                    self._mark_failure(ep, norm, e)
                    if pool_slot is not None and self.node_pool is not None:
                        self.node_pool.record_failure(pool_slot, error=norm)
                        self.node_pool.release(pool_slot)
                    span.set_error(
                        error_type=type(e).__name__,
                        error_code=getattr(norm, "code", None),
                        http_status=getattr(norm, "http_status", None),
                        outcome="failover",
                    )
                    return None

        # 0) Try node pool if configured (role/model/tag-aware). Fallback to existing logic if none usable.
        if self.node_pool is not None:
            prefer_tags = getattr(role_hint, "prefer_tags", None) if role_hint else None
            requested_model = getattr(role_hint, "model", None) if role_hint else None
            excluded_nodes: set[str] = set()
            max_pool_attempts = 0
            try:
                max_pool_attempts = int(getattr(getattr(self.node_pool, "config", None), "max_attempts_per_request", 3) or 3)
            except Exception:
                max_pool_attempts = 3
            max_pool_attempts = max(1, min(max_pool_attempts, 10))
            pool_tried = False
            for _ in range(max_pool_attempts):
                slot = self.node_pool.acquire(model=requested_model, role=role, prefer_tags=prefer_tags, exclude=excluded_nodes)
                if slot is None:
                    break
                pool_tried = True
                excluded_nodes.add(slot.node.name)
                node = slot.node
                model_name = requested_model if (requested_model and requested_model in node.models) else (node.models[0] if node.models else (requested_model or ""))
                ep = ProviderEndpoint(
                    name=node.name,
                    base_url=node.endpoint,
                    model=model_name,
                    api_key_env=node.api_key_env or "",
                    timeout=getattr(node, "timeout", 120),
                )
                result = _attempt(ep, "node", pool_slot=slot, node_name=node.name)
                if result is not None:
                    return result
            if pool_tried:
                record_event("node_selection_fallback", role=role, reason="no_successful_node")

        # 1) Try role-specific preferred endpoint first (if provided), then fallback to chain.
        preferred = self._resolve_role_specific_endpoint(role, role_hint) if role_hint else None
        if preferred is not None:
            result = _attempt(preferred, "role_specific")
            if result is not None:
                return result
            record_event(
                "role_selection_fallback",
                role=role,
                requested_provider=getattr(role_hint, "provider", None),
                requested_model=getattr(role_hint, "model", None),
                reason="role_specific_failed",
            )
            # continue to normal chain (may retry same endpoint if present; cooldown/health rules still apply)

        for ep in candidates:
            result = _attempt(ep, "chain")
            if result is not None:
                return result

        raise RuntimeError(
            f"Kaikki roolin '{role}' mallit epäonnistuivat:\n  - " + "\n  - ".join(errors)
        )
