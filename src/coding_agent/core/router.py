from __future__ import annotations

import logging
import os
import random
import time
import urllib.error
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

logger = logging.getLogger(__name__)

from .config import AgentConfig, reload_global_dotenv_if_changed
from .errors import ErrorParser, OPENAI_COMPATIBLE, PROVIDER_CONFIGS
from .errors.classify import (
    PROVIDER_CONCURRENCY_LIMIT,
    PROVIDER_DAILY_LIMIT,
    PROVIDER_PERMANENT_MODEL,
    PROVIDER_QUOTA,
    PROVIDER_RATE_LIMIT,
    PROVIDER_TRANSIENT,
    classify_provider_error,
)
from .observability import get_current_trace, record_event, record_llm_io, trace_span
from .output_guard import guard_output
from .pool import NodePool, nodes_from_config, pool_config_from_dict
from .providers.openai_compat import ProviderEndpoint, ProviderResponseError, post_chat_completion

try:
    from .providers.openai_compat import post_chat_completion_result  # type: ignore
except Exception:  # pragma: no cover
    post_chat_completion_result = None  # type: ignore

_ORIG_POST_CHAT_COMPLETION = post_chat_completion
_ORIG_POST_CHAT_COMPLETION_RESULT = post_chat_completion_result


@dataclass
class ChatResponse:
    content: str
    provider_used: str
    model_used: str
    finish_reason: str | None = None
    usage: dict | None = None


@dataclass
class RoleHint:
    """Role-specific provider/model preferences for a single router call."""
    role: str
    model: str | None = None
    provider: str | None = None
    temperature: float | None = None
    prefer_tags: list[str] | tuple[str, ...] | set[str] | frozenset[str] | None = None


@dataclass
class Needs:
    """Task requirements for capability-aware routing/validation."""

    max_ctx: int = 4096
    tools: bool = False
    json_output: bool = False
    min_quality: str = "any"


TIER_PRIORITY = {"local": 0, "free": 1, "paid": 2}
EXPONENTIAL_COOLDOWN_CLASSES = frozenset({
    PROVIDER_TRANSIENT,
    PROVIDER_RATE_LIMIT,
    PROVIDER_CONCURRENCY_LIMIT,
})


@dataclass
class ProviderHealth:
    failures: int = 0
    open_until: float = 0.0
    half_open: bool = False
    last_error_code: str | None = None
    cooldown_level: int = 0
    latency_ema_ms: float = 0.0


def _provider_config_for_endpoint(ep: ProviderEndpoint):
    name = (ep.name or "").lower()
    if name == "local" or name.startswith(("local-", "local_")):
        return PROVIDER_CONFIGS["local"]
    base = (ep.base_url or "").lower()
    host = ""
    try:
        host = (urlsplit(ep.base_url).hostname or "").lower()
    except Exception:
        host = ""
    for key, cfg in PROVIDER_CONFIGS.items():
        if key == "local":
            continue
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
        hot_reload: bool = False,
        config_path: str | None = None,
        state_db: Any | None = None,
    ):
        self.role_chains = role_chains
        self.cooldown_seconds = max(1, int(cooldown_seconds))
        self.max_cooldown_seconds = max_cooldown_seconds or max(self.cooldown_seconds * 8, 3600)
        self.max_llm_calls_per_run = max(1, int(max_llm_calls_per_run))
        self.provider_endpoints = dict(provider_endpoints or {})
        self.node_pool = node_pool
        self.hot_reload = bool(hot_reload)
        self.config_path = str(config_path) if config_path else None
        self.state_db = state_db
        self._config_mtime_ns: int | None = None
        if self.config_path:
            try:
                p = Path(self.config_path)
                if p.is_file():
                    self._config_mtime_ns = p.stat().st_mtime_ns
            except Exception:
                self._config_mtime_ns = None
        self._health: dict[tuple[str, str], ProviderHealth] = {}
        self._parser_cache: dict[tuple[str, str], ErrorParser] = {}
        # legacy compatibility for tests/introspection
        self._cooldowns: dict[tuple[str, str], float] = {}
        self._run_call_counts: dict[str, int] = {}
        self._load_persisted_health()

    @classmethod
    def from_config(cls, config: AgentConfig) -> "ModelRouter":
        providers = {
            name: ProviderEndpoint(
                name=p.name,
                base_url=p.base_url,
                model=p.model,
                api_key_env=p.api_key_env,
                timeout=p.timeout,
                max_ctx=int(getattr(p, "max_ctx", 4096)),
                supports_tools=bool(getattr(p, "supports_tools", False)),
                supports_json_mode=getattr(p, "supports_json_mode", None),
                tier=str(getattr(p, "tier", "paid") or "paid"),
                cost_in=float(getattr(p, "cost_in", 0.0)),
                cost_out=float(getattr(p, "cost_out", 0.0)),
            )
            for name, p in config.providers.items()
        }
        role_chains: dict[str, list[ProviderEndpoint]] = {}
        for role, chain in config.role_chains.items():
            role_chains[role] = [providers[name] for name in chain]
        state_db = None
        state_db_path = str(getattr(config, "state_db_path", "") or "").strip()
        if state_db_path:
            try:
                from .state_db import StateDB

                state_db = StateDB(state_db_path)
            except Exception:
                state_db = None

        node_pool = None
        try:
            cfg_nodes = getattr(config, "nodes", {}) or {}
            if cfg_nodes:
                nodes_raw = {name: (n.to_dict() if hasattr(n, "to_dict") else n) for name, n in cfg_nodes.items()}
                pool_raw = config.pool.to_dict() if hasattr(getattr(config, "pool", None), "to_dict") else (getattr(config, "pool", {}) or {})
                node_pool = NodePool(
                    nodes=nodes_from_config(nodes_raw),
                    config=pool_config_from_dict(pool_raw),
                    state_db=state_db,
                )
        except Exception:
            node_pool = None

        return cls(
            role_chains=role_chains,
            cooldown_seconds=config.cooldown_seconds,
            max_cooldown_seconds=getattr(config, "max_cooldown_seconds", None),
            max_llm_calls_per_run=getattr(config, "max_llm_calls_per_run", 40),
            provider_endpoints=providers,
            node_pool=node_pool,
            hot_reload=bool(getattr(config, "hot_reload", False)),
            config_path=str(getattr(config, "config_path", "") or "") or None,
            state_db=state_db,
        )

    def _reload_config_if_changed(self) -> bool:
        if not self.hot_reload or not self.config_path:
            return False
        try:
            p = Path(self.config_path)
            if not p.is_file():
                return False
            mtime_ns = p.stat().st_mtime_ns
        except Exception:
            return False
        if self._config_mtime_ns is not None and mtime_ns == self._config_mtime_ns:
            return False

        try:
            new_config = AgentConfig.load(p)
        except Exception as e:
            record_event("config_reload_failed", path=str(p), error=str(e)[:200], error_type=type(e).__name__)
            return False

        # Rebuild provider/role/pool state; preserve health and run budgets.
        providers = {
            name: ProviderEndpoint(
                name=pc.name,
                base_url=pc.base_url,
                model=pc.model,
                api_key_env=pc.api_key_env,
                timeout=pc.timeout,
                max_ctx=int(getattr(pc, "max_ctx", 4096)),
                supports_tools=bool(getattr(pc, "supports_tools", False)),
                supports_json_mode=getattr(pc, "supports_json_mode", None),
                tier=str(getattr(pc, "tier", "paid") or "paid"),
                cost_in=float(getattr(pc, "cost_in", 0.0)),
                cost_out=float(getattr(pc, "cost_out", 0.0)),
            )
            for name, pc in new_config.providers.items()
        }
        role_chains: dict[str, list[ProviderEndpoint]] = {}
        for role, chain in new_config.role_chains.items():
            role_chains[role] = [providers[name] for name in chain if name in providers]

        node_pool = None
        try:
            cfg_nodes = getattr(new_config, "nodes", {}) or {}
            if cfg_nodes:
                nodes_raw = {name: (n.to_dict() if hasattr(n, "to_dict") else n) for name, n in cfg_nodes.items()}
                pool_raw = new_config.pool.to_dict() if hasattr(getattr(new_config, "pool", None), "to_dict") else (getattr(new_config, "pool", {}) or {})
                node_pool = NodePool(nodes=nodes_from_config(nodes_raw), config=pool_config_from_dict(pool_raw))
                # Preserve node health/cooldown state for matching node names.
                old_pool = self.node_pool
                if old_pool is not None:
                    for name, old_slot in getattr(old_pool, "slots", {}).items():
                        new_slot = node_pool.get_slot(name)
                        if new_slot is None:
                            continue
                        try:
                            new_slot.health = old_slot.health
                            new_slot.active_count = 0
                        except Exception:
                            pass
        except Exception:
            node_pool = self.node_pool

        self.role_chains = role_chains
        self.provider_endpoints = providers
        self.node_pool = node_pool
        self._parser_cache.clear()
        self.cooldown_seconds = max(1, int(getattr(new_config, "cooldown_seconds", self.cooldown_seconds)))
        self.max_cooldown_seconds = int(getattr(new_config, "max_cooldown_seconds", self.max_cooldown_seconds))
        self.max_llm_calls_per_run = max(1, int(getattr(new_config, "max_llm_calls_per_run", self.max_llm_calls_per_run)))
        self.hot_reload = bool(getattr(new_config, "hot_reload", self.hot_reload))
        self._config_mtime_ns = mtime_ns
        record_event("config_reloaded", path=str(p))
        return True

    def _load_persisted_health(self) -> None:
        db = getattr(self, "state_db", None)
        if db is None:
            return
        try:
            rows = db.load_provider_health()
        except Exception:
            return
        now_mono = time.monotonic()
        now_wall = time.time()
        for row in rows:
            key = (str(row.provider), str(row.model))
            open_until = 0.0
            if float(row.open_until or 0.0) > now_wall:
                open_until = now_mono + max(0.0, float(row.open_until) - now_wall)
            h = ProviderHealth(
                failures=int(row.failures or 0),
                open_until=open_until,
                half_open=bool(row.half_open) and open_until == 0.0,
                last_error_code=row.last_error_code,
                cooldown_level=int(row.cooldown_level or 0),
                latency_ema_ms=float(row.latency_ema_ms or 0.0),
            )
            self._health[key] = h
            if open_until > 0:
                self._cooldowns[key] = open_until

    def _persist_provider_health(self, ep: ProviderEndpoint) -> None:
        db = getattr(self, "state_db", None)
        if db is None:
            return
        try:
            from .state_db import ProviderHealthRow

            h = self._get_health(ep)
            now_mono = time.monotonic()
            now_wall = time.time()
            open_until_wall = 0.0
            if h.open_until > now_mono:
                open_until_wall = now_wall + max(0.0, h.open_until - now_mono)
            row = ProviderHealthRow(
                provider=ep.name,
                model=ep.model,
                failures=int(h.failures),
                open_until=float(open_until_wall),
                half_open=bool(h.half_open),
                last_error_code=h.last_error_code,
                cooldown_level=int(h.cooldown_level),
                latency_ema_ms=float(h.latency_ema_ms),
                updated_at=now_wall,
            )
            db.save_provider_health(row)
        except Exception:
            return

    def _record_usage(self, key: str, delta: float = 1.0) -> None:
        db = getattr(self, "state_db", None)
        if db is None:
            return
        try:
            db.increment_usage(key, delta)
        except Exception:
            return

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

    def _compute_cooldown(self, h: ProviderHealth, norm, failure_class: str) -> float:
        if failure_class == PROVIDER_PERMANENT_MODEL:
            return 86400.0
        if failure_class == PROVIDER_DAILY_LIMIT:
            delay = getattr(norm, "retry_after", None)
            return 86400.0 if delay is None else max(1.0, min(delay, 86400.0))
        if failure_class == PROVIDER_QUOTA:
            return float(self.max_cooldown_seconds)
        if failure_class not in EXPONENTIAL_COOLDOWN_CLASSES:
            return 0.0

        base = float(self.cooldown_seconds)
        if failure_class == PROVIDER_RATE_LIMIT:
            base = max(30.0, min(base, 300.0))
        elif failure_class == PROVIDER_CONCURRENCY_LIMIT:
            base = min(base, 5.0)
        level = max(1, h.cooldown_level + 1)
        exp = base * (2 ** max(0, level - 1))
        jitter = random.uniform(0.8, 1.2)
        retry_after = getattr(norm, "retry_after", None) or 0.0
        return max(1.0, min(max(exp * jitter, retry_after), float(self.max_cooldown_seconds)))

    def _mark_success(self, ep: ProviderEndpoint, latency_ms: float | None = None) -> None:
        h = self._get_health(ep)
        h.failures = 0
        h.cooldown_level = 0
        h.open_until = 0.0
        h.half_open = False
        h.last_error_code = None
        if latency_ms is not None:
            val = max(0.0, float(latency_ms))
            h.latency_ema_ms = val if h.latency_ema_ms <= 0 else (0.8 * h.latency_ema_ms + 0.2 * val)
        self._sync_legacy_cooldown(ep)
        self._persist_provider_health(ep)
        self._record_usage("llm_calls_total", 1)
        self._record_usage("llm_calls_success", 1)
        try:
            db = getattr(self, "state_db", None)
            if db is not None and hasattr(db, "record_model_stat"):
                db.record_model_stat(provider=ep.name, model=ep.model, success=True, latency_ms=latency_ms)
        except Exception:
            pass

    def _mark_failure(self, ep: ProviderEndpoint, norm, exc: Exception, latency_ms: float | None = None, on_event=None, attempt: int = 0) -> None:
        h = self._get_health(ep)
        h.failures += 1
        h.last_error_code = getattr(norm, "code", None)
        if latency_ms is not None:
            val = max(0.0, float(latency_ms))
            h.latency_ema_ms = val if h.latency_ema_ms <= 0 else (0.8 * h.latency_ema_ms + 0.2 * val)
        failure_class = classify_provider_error(norm)
        cooldown = self._compute_cooldown(h, norm, failure_class)
        if cooldown > 0:
            if failure_class in EXPONENTIAL_COOLDOWN_CLASSES:
                h.cooldown_level = min(h.cooldown_level + 1, 10)
            h.open_until = time.monotonic() + cooldown
            h.half_open = False
            provider_code = getattr(norm, "provider_code", None)
            record_event(
                "circuit_open",
                provider=ep.name,
                model=ep.model,
                cooldown_seconds=round(cooldown, 2),
                failures=h.failures,
                error_code=h.last_error_code,
                provider_code=provider_code,
            )
            logger.warning(
                "Provider on cooldown: %s/%s cooldown=%.0fs error=%s failures=%d",
                ep.name, ep.model, cooldown, h.last_error_code, h.failures,
            )
            detail = f"cooldown={cooldown:.0f}s error={h.last_error_code}"
            if provider_code:
                detail += f" provider_code={provider_code}"
            self._emit_event(on_event, "provider_down", ep, attempt, detail)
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
        self._persist_provider_health(ep)
        self._record_usage("llm_calls_total", 1)
        self._record_usage("llm_calls_failed", 1)
        try:
            db = getattr(self, "state_db", None)
            if db is not None and hasattr(db, "record_model_stat"):
                err_code = str(getattr(norm, "code", "") or "") or None
                db.record_model_stat(
                    provider=ep.name,
                    model=ep.model,
                    success=False,
                    latency_ms=latency_ms,
                    error_code=err_code,
                    failure_class=err_code or type(exc).__name__,
                )
        except Exception:
            pass

    # compatibility with old behavior/tests
    def _set_cooldown(self, ep: ProviderEndpoint) -> None:
        h = self._get_health(ep)
        h.cooldown_level = max(1, h.cooldown_level)
        h.open_until = time.monotonic() + float(self.cooldown_seconds)
        h.half_open = False
        self._sync_legacy_cooldown(ep)

    def _normalize_error(self, ep: ProviderEndpoint, exc: Exception):
        if isinstance(exc, ProviderResponseError):
            return exc.normalized
        key = (ep.name, ep.base_url)
        parser = self._parser_cache.get(key)
        if parser is None:
            parser = ErrorParser(provider=ep.name, config=_provider_config_for_endpoint(ep))
            self._parser_cache[key] = parser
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

    def _format_error(self, ep: ProviderEndpoint, norm) -> str:
        parts = [f"{ep.name}/{ep.model}", getattr(norm, "code", "UNKNOWN_ERROR")]
        if getattr(norm, "http_status", None) is not None:
            parts.append(f"HTTP {norm.http_status}")
        if getattr(norm, "response_http_status", None) is not None:
            parts.append(f"(response HTTP {norm.response_http_status})")
        if getattr(norm, "provider_code", None) is not None:
            parts.append(f"provider_code={norm.provider_code}")
        if getattr(norm, "message", None):
            msg = str(norm.message).replace("\n", " ")[:200]
            parts.append(msg)
        return ": ".join(parts[:2]) + (" " + " ".join(parts[2:]) if len(parts) > 2 else "")

    @staticmethod
    def _meets_needs(ep: ProviderEndpoint, needs: "Needs | None") -> bool:
        if needs is None:
            return True
        if int(getattr(ep, "max_ctx", 4096)) < int(getattr(needs, "max_ctx", 0) or 0):
            return False
        if bool(getattr(needs, "tools", False)) and not bool(getattr(ep, "supports_tools", False)):
            return False
        if bool(getattr(needs, "json_output", False)) and getattr(ep, "supports_json_mode", None) is False:
            return False
        return True

    @staticmethod
    def _is_valid(validator, text: str) -> bool:
        if validator is None:
            return True
        try:
            return bool(validator(text))
        except Exception:
            return False

    @staticmethod
    def _emit_event(on_event, event: str, ep: ProviderEndpoint, attempt: int, detail: str | None = None) -> None:
        if on_event is None:
            return
        try:
            on_event({"event": event, "model": ep.model, "provider": ep.name, "attempt": attempt, "detail": detail})
        except Exception:
            pass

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
        """Return (content, usage_dict_or_none, finish_reason_or_none).

        Supports legacy monkeypatches of post_chat_completion.
        """
        use_result_api = post_chat_completion_result is not None and post_chat_completion is _ORIG_POST_CHAT_COMPLETION
        call_fn = post_chat_completion_result if use_result_api else post_chat_completion
        try:
            out = call_fn(ep=ep, api_key=api_key, messages=messages, temperature=temperature)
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
            out = call_fn(
                ep=ep,
                api_key=api_key,
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                temperature=temperature,
            )

        if hasattr(out, "content"):
            usage = getattr(out, "usage", None)
            finish_reason = getattr(out, "finish_reason", None)
            return (
                getattr(out, "content"),
                usage if isinstance(usage, dict) else None,
                str(finish_reason) if finish_reason is not None else None,
            )
        if isinstance(out, tuple) and len(out) >= 1:
            usage = out[1] if len(out) > 1 and isinstance(out[1], dict) else None
            finish_reason = out[2] if len(out) > 2 and isinstance(out[2], str) else None
            return out[0], usage, finish_reason
        return out, None, None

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
                    max_ctx=int(getattr(ep, "max_ctx", 4096)),
                    supports_tools=bool(getattr(ep, "supports_tools", False)),
                    supports_json_mode=getattr(ep, "supports_json_mode", None),
                    tier=str(getattr(ep, "tier", "paid") or "paid"),
                    cost_in=float(getattr(ep, "cost_in", 0.0)),
                    cost_out=float(getattr(ep, "cost_out", 0.0)),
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
        needs: "Needs | None" = None,
        validator=None,
        on_event=None,
        output_kind: str = "text",
        guard_schema: dict | None = None,
        exclude_providers: set[str] | list[str] | None = None,
    ) -> ChatResponse:
        return self.complete_messages(
            role=role,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=temperature,
            role_hint=role_hint,
            needs=needs,
            validator=validator,
            on_event=on_event,
            output_kind=output_kind,
            guard_schema=guard_schema,
            exclude_providers=exclude_providers,
        )

    def complete_messages(
        self,
        role: str,
        messages: list[dict],
        temperature: float = 0.1,
        role_hint: "RoleHint | None" = None,
        needs: "Needs | None" = None,
        validator=None,
        on_event=None,
        output_kind: str = "text",
        guard_schema: dict | None = None,
        exclude_providers: set[str] | list[str] | None = None,
    ) -> ChatResponse:
        # Keys: reload .env when changed (cheap mtime check, override=True for keys in file).
        try:
            reload_global_dotenv_if_changed()
        except Exception:
            pass
        # Config: opt-in via agent.hot_reload to avoid surprising mid-run behavior changes.
        if getattr(self, "hot_reload", False):
            try:
                self._reload_config_if_changed()
            except Exception:
                pass

        candidates = list(self.role_chains.get(role) or [])
        if not candidates:
            raise ValueError(f"Tuntematon rooli: {role}")

        excluded = {str(x) for x in (exclude_providers or []) if str(x)}

        if needs is not None:
            candidates = [ep for ep in candidates if self._meets_needs(ep, needs)]
            if not candidates:
                raise RuntimeError(
                    f"Ei roolin '{role}' mallia joka täyttää vaatimukset: {needs}"
                )
        if excluded:
            candidates = [ep for ep in candidates if ep.name not in excluded]
            if not candidates:
                raise RuntimeError(
                    f"Ei roolin '{role}' mallia käytettävissä (excluded_providers={sorted(excluded)!r})"
                )

        errors: list[str] = []
        failed_endpoints: set[tuple[str, str, str]] = set()
        last_validation_provider: str | None = None
        attempt_no = 0
        effective_temperature = temperature
        if role_hint and role_hint.temperature is not None:
            effective_temperature = float(role_hint.temperature)
        max_attempts_per_model = 2 if validator is not None else 1

        def _attempt(ep: ProviderEndpoint, selection_path: str, *, pool_slot=None, node_name: str | None = None) -> ChatResponse | None:
            nonlocal attempt_no, last_validation_provider
            if ep.name in excluded:
                errors.append(f"{ep.name}/{ep.model}: excluded (content-failure escalation)")
                record_event("provider_excluded_skip", role=role, provider=ep.name, model=ep.model, selection_path=selection_path)
                self._emit_event(on_event, "provider_excluded", ep, attempt_no, "excluded")
                if pool_slot is not None and self.node_pool is not None:
                    self.node_pool.release(pool_slot)
                return None
            api_key = "ollama"
            if ep.api_key_env:
                api_key = os.environ.get(ep.api_key_env, "")
                if not api_key:
                    errors.append(f"{ep.name}: ympäristömuuttuja {ep.api_key_env} puuttuu")
                    self._emit_event(on_event, "missing_api_key", ep, attempt_no, ep.api_key_env)
                    if pool_slot is not None and self.node_pool is not None:
                        self.node_pool.release(pool_slot)
                    return None

            endpoint_key = (ep.base_url.rstrip("/"), ep.model, api_key)
            if endpoint_key in failed_endpoints:
                if pool_slot is not None and self.node_pool is not None:
                    self.node_pool.release(pool_slot)
                return None
            if self._is_on_cooldown(ep):
                failed_endpoints.add(endpoint_key)
                errors.append(f"{ep.name}/{ep.model}: jäähyllä (cooldown)")
                record_event(
                    "provider_cooldown_skip",
                    role=role,
                    provider=ep.name,
                    model=ep.model,
                    selection_path=selection_path,
                    node=node_name,
                )
                self._emit_event(on_event, "cooldown_skip", ep, attempt_no, "cooldown")
                if pool_slot is not None and self.node_pool is not None:
                    self.node_pool.release(pool_slot)
                return None

            attempt_messages = list(messages)
            last_latency_ms: float | None = None
            for local_attempt in range(1, max_attempts_per_model + 1):
                self._check_and_inc_run_budget()
                attempt_no += 1
                start_perf = time.perf_counter()
                trace_ctx = get_current_trace()
                record_llm_io(
                    phase="request",
                    api_key=api_key,
                    request_id=trace_ctx.request_id if trace_ctx else None,
                    role=role,
                    provider=ep.name,
                    model=ep.model,
                    attempt=attempt_no,
                    selection_path=selection_path,
                    node=node_name,
                    temperature=effective_temperature,
                    messages=attempt_messages,
                )
                with trace_span(
                    role=role,
                    provider=ep.name,
                    model=ep.model,
                    attempt=attempt_no,
                    selection_path=selection_path,
                    node=node_name,
                ) as span:
                    try:
                        content, usage, finish_reason = self._call_provider(ep, api_key, attempt_messages, effective_temperature)
                        record_llm_io(
                            phase="response",
                            api_key=api_key,
                            request_id=trace_ctx.request_id if trace_ctx else None,
                            role=role,
                            provider=ep.name,
                            model=ep.model,
                            attempt=attempt_no,
                            finish_reason=finish_reason,
                            usage=usage,
                            content=str(content),
                        )
                        if isinstance(usage, dict):
                            in_t = usage.get("prompt_tokens") or usage.get("input_tokens")
                            out_t = usage.get("completion_tokens") or usage.get("output_tokens")
                            in_i = int(in_t) if isinstance(in_t, (int, float)) else None
                            out_i = int(out_t) if isinstance(out_t, (int, float)) else None
                            span.set_usage(input_tokens=in_i, output_tokens=out_i)
                            if in_i is not None and in_i >= 0:
                                self._record_usage("tokens_input_total", in_i)
                            if out_i is not None and out_i >= 0:
                                self._record_usage("tokens_output_total", out_i)
                        latency_ms = (time.perf_counter() - start_perf) * 1000.0
                        last_latency_ms = latency_ms
                        text = str(content)
                        effective_kind = output_kind
                        if effective_kind == "text" and needs is not None and getattr(needs, "json_output", False):
                            effective_kind = "json"
                        guard = guard_output(
                            text,
                            role=role,
                            expected=effective_kind,
                            schema=guard_schema,
                            finish_reason=finish_reason,
                        )
                        try:
                            record_event(
                                "llm_output_guard",
                                role=role,
                                provider=ep.name,
                                model=ep.model,
                                ok=guard.ok,
                                error_type=guard.error_type,
                                failure_class=guard.failure_class,
                                detail=str(
                                    guard.details.get("reason")
                                    or guard.details.get("msg")
                                    or guard.details.get("detail")
                                    or ""
                                )[:200],
                                expected=effective_kind,
                                finish_reason=finish_reason,
                            )
                        except Exception:
                            pass
                        if not guard.ok and validator is not None:
                            # Preserve validator side effects (e.g. orchestrator parse-failure capture)
                            self._is_valid(validator, text)
                        if guard.ok and self._is_valid(validator, text):
                            self._mark_success(ep, latency_ms=latency_ms)
                            if pool_slot is not None and self.node_pool is not None:
                                self.node_pool.record_success(pool_slot, latency_ms=latency_ms)
                                self.node_pool.release(pool_slot)
                            span.record.outcome = "success"
                            self._emit_event(on_event, "ok", ep, attempt_no, None)
                            return ChatResponse(
                                content=text,
                                provider_used=ep.name,
                                model_used=ep.model,
                                finish_reason=finish_reason,
                                usage=usage if isinstance(usage, dict) else None,
                            )

                        # API call succeeded but output failed guard/validation; try repair on same endpoint.
                        failure_kind = "output_guard" if not guard.ok else "validation"
                        failure_code = guard.error_type.upper() if not guard.ok and guard.error_type else "VALIDATION_FAILED"
                        errors.append(
                            f"{ep.name}/{ep.model}: {failure_kind} hylkäsi vastauksen "
                            f"({failure_code}, attempt {local_attempt}/{max_attempts_per_model})"
                        )
                        span.set_error(
                            error_type="OutputGuardError" if not guard.ok else "ValidationError",
                            error_code=failure_code,
                            outcome="retry" if local_attempt < max_attempts_per_model else "failover",
                        )
                        self._emit_event(on_event, "invalid", ep, attempt_no, failure_code.lower())
                        if local_attempt < max_attempts_per_model:
                            repair_msg = (
                                "Edellinen vastaus ei läpäissyt validointia. "
                                "Palauta korjattu, itsenäinen vastaus samassa muodossa. "
                                "Vastaa vain korjattu sisältö, ei selityksiä."
                            )
                            if not guard.ok:
                                repair_msg = (
                                    f"Edellinen vastaus hylättiin output guard -tarkistuksessa: {guard.error_type}. "
                                    "Palauta korjattu, itsenäinen vastaus samassa odotetussa muodossa. "
                                    "Vastaa vain korjattu sisältö, ei selityksiä."
                                )
                            attempt_messages = list(attempt_messages) + [
                                {"role": "assistant", "content": text},
                                {"role": "user", "content": repair_msg},
                            ]
                            continue

                        self._mark_success(ep, latency_ms=last_latency_ms)
                        if pool_slot is not None and self.node_pool is not None:
                            self.node_pool.record_success(pool_slot, latency_ms=last_latency_ms)
                            self.node_pool.release(pool_slot)
                        record_event(
                            "provider_validation_exhausted",
                            role=role,
                            provider=ep.name,
                            model=ep.model,
                            selection_path=selection_path,
                            node=node_name,
                            attempts=max_attempts_per_model,
                            failure_kind=failure_kind,
                            failure_code=failure_code,
                        )
                        last_validation_provider = ep.name
                        return None
                    except Exception as e:
                        latency_ms = (time.perf_counter() - start_perf) * 1000.0
                        record_llm_io(
                            phase="error",
                            api_key=api_key,
                            request_id=trace_ctx.request_id if trace_ctx else None,
                            role=role,
                            provider=ep.name,
                            model=ep.model,
                            attempt=attempt_no,
                            error_type=type(e).__name__,
                            error=str(e),
                        )
                        norm = self._normalize_error(ep, e)
                        failed_endpoints.add(endpoint_key)
                        formatted = self._format_error(ep, norm)
                        errors.append(formatted)
                        self._mark_failure(ep, norm, e, latency_ms=latency_ms, on_event=on_event, attempt=attempt_no)
                        if pool_slot is not None and self.node_pool is not None:
                            self.node_pool.record_failure(pool_slot, error=norm)
                            self.node_pool.release(pool_slot)
                        span.set_error(
                            error_type=type(e).__name__,
                            error_code=getattr(norm, "code", None),
                            http_status=getattr(norm, "http_status", None),
                            outcome="failover",
                        )
                        if norm.provider_code is not None:
                            span.record.meta["provider_code"] = norm.provider_code
                        if norm.retry_after is not None:
                            span.record.meta["retry_after"] = norm.retry_after
                        if norm.response_http_status is not None:
                            span.record.meta["response_http_status"] = norm.response_http_status
                        self._emit_event(on_event, "error", ep, attempt_no, str(e))
                        return None

            if pool_slot is not None and self.node_pool is not None:
                self.node_pool.release(pool_slot)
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
                slot = self.node_pool.acquire(
                    model=requested_model,
                    role=role,
                    prefer_tags=prefer_tags,
                    exclude=excluded_nodes,
                    needs=needs,
                )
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
                    max_ctx=int(getattr(node, "max_ctx", 4096)),
                    supports_tools=bool(getattr(node, "supports_tools", False)),
                    supports_json_mode=getattr(node, "supports_json_mode", None),
                    tier=str(getattr(node, "tier", "paid") or "paid"),
                    cost_in=float(getattr(node, "cost_in", 0.0)),
                    cost_out=float(getattr(node, "cost_out", 0.0)),
                )
                result = _attempt(ep, "node", pool_slot=slot, node_name=node.name)
                if result is not None:
                    return result
            if pool_tried:
                record_event("node_selection_fallback", role=role, reason="no_successful_node")

        # 1) Try role-specific preferred endpoint first (if provided), then fallback to chain.
        preferred = self._resolve_role_specific_endpoint(role, role_hint) if role_hint else None
        if preferred is not None and preferred.name in excluded:
            errors.append(f"{preferred.name}/{preferred.model}: excluded (content-failure escalation)")
            record_event(
                "role_selection_fallback",
                role=role,
                requested_provider=getattr(role_hint, "provider", None),
                requested_model=getattr(role_hint, "model", None),
                reason="excluded",
            )
            preferred = None
        if preferred is not None and not self._meets_needs(preferred, needs):
            errors.append(f"{preferred.name}/{preferred.model}: ei täytä vaatimuksia ({needs})")
            record_event(
                "role_selection_fallback",
                role=role,
                requested_provider=getattr(role_hint, "provider", None),
                requested_model=getattr(role_hint, "model", None),
                reason="needs_not_met",
            )
            preferred = None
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

        err = RuntimeError(
            f"Kaikki roolin '{role}' mallit epäonnistuivat:\n  - " + "\n  - ".join(errors)
        )
        err.validation_exhausted = any(
            ("validointi hylkäsi" in str(e) or "hylkäsi vastauksen" in str(e))
            for e in errors
        )  # type: ignore[attr-defined]
        err.router_errors = list(errors)  # type: ignore[attr-defined]
        if last_validation_provider:
            err.provider_used = last_validation_provider  # type: ignore[attr-defined]
        raise err
