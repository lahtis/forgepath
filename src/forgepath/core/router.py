from __future__ import annotations

import asyncio
import json
import logging
import math
import os
import random
import sqlite3
import time
import urllib.error
from dataclasses import asdict, dataclass, replace
from hashlib import sha256
from pathlib import Path
from threading import Event, RLock
from typing import Any
from uuid import uuid4

from .api_budgets import ApiBudgetConfig, BudgetScope
from .config import AgentConfig, get_global_config_path, reload_global_dotenv_if_changed
from .context_budget import fit_context
from .errors import ErrorParser
from .errors.classify import (
    PROVIDER_CONCURRENCY_LIMIT,
    PROVIDER_DAILY_LIMIT,
    PROVIDER_PERMANENT_MODEL,
    PROVIDER_QUOTA,
    PROVIDER_RATE_LIMIT,
    PROVIDER_TRANSIENT,
    classify_provider_error,
)
from .errors.codes import (
    CONCURRENCY_LIMIT_EXCEEDED,
    LOCAL_CONNECTION_FAILED,
    MODEL_REQUIRES_PAID_PLAN,
    NOT_FOUND,
    QUOTA_EXCEEDED,
    RATE_LIMIT_EXCEEDED,
    SERVICE_UNAVAILABLE,
)
from .errors.providers import MISTRAL, MISTRAL_CAPACITY_CODES, provider_error_config
from .limit_catalog import ProviderConfig as ProviderLimitConfig
from .limit_catalog import ProviderRateLimitStore
from .model_identity import resolve_model_identity
from .model_quality import (
    QUALITY_MODES,
    ModelQuality,
    ModelQualityConfig,
    quality_context,
    selection_score,
)
from .model_sync import fetch_model_ids, model_in_list, suggest_available_model
from .observability import get_current_trace, record_event, record_llm_io, trace_span
from .output_guard import guard_output
from .pool import Node, NodePool, NodeSlot, NodeState, nodes_from_config, pool_config_from_dict
from .prompts import edit_json_repair_prompt
from .provider_error_policy import ErrorPolicyMatch
from .providers.openai_compat import (
    ProviderCancelledError,
    ProviderEndpoint,
    ProviderResponseError,
    post_chat_completion,
)
from .rate_limits import (
    DIMENSIONS,
    QuotaSnapshot,
    QuotaWindow,
    RateLimitConfig,
    RateLimitTracker,
    extract_rate_limit_headers,
    parse_token_count,
)
from .redaction import scrub_secret_text
from .state_db import QuotaLimitRow
from .token_estimation import estimate_messages_tokens
from .utils.safe_http_common import extract_error_code_header

try:
    from .providers.openai_compat import post_chat_completion_result  # type: ignore
except Exception:  # pragma: no cover
    post_chat_completion_result = None  # type: ignore

logger = logging.getLogger(__name__)

_ORIG_POST_CHAT_COMPLETION = post_chat_completion
_ORIG_POST_CHAT_COMPLETION_RESULT = post_chat_completion_result


@dataclass
class ChatResponse:
    content: str
    provider_used: str
    model_used: str
    finish_reason: str | None = None
    usage: dict | None = None
    validation_retries: int = 0


class ProvidersUnavailableError(RuntimeError):
    """Cooldown or rate limits prevented any model request for this routing call."""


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
LOCAL_RECONNECT_BASE_SECONDS = 5.0
LOCAL_RECONNECT_MAX_SECONDS = 30.0
# Error codes that mean the configured model will never work without a config

_NON_CHAT_MODEL_MARKERS = (
    "safeguard", "prompt-guard", "prompt_guard", "whisper", "transcribe",
    "embedding", "embed", "moderation", "audio", "image", "vision",
    "translate", "translation", "ocr", "rerank", "tts", "speech",
    "music", "lyria", "kokoro", "banana", "sound", "sfx",
)
_NON_CHAT_LANG_TOKENS = {
    "english", "arabic", "saudi", "chinese", "spanish", "french", "german",
    "japanese", "korean", "portuguese", "russian", "hindi", "turkish",
}


def _is_likely_chat_model_name(name: str) -> bool:
    n = str(name or "").strip().lower()
    if not n:
        return False
    if any(marker in n for marker in _NON_CHAT_MODEL_MARKERS):
        return False
    tokens = [t for t in "".join(ch if ch.isalnum() else " " for ch in n).split() if t]
    return not any(t in _NON_CHAT_LANG_TOKENS for t in tokens)

# change (or a model pull on a local runtime). These are quarantined for Ollama
# endpoints too, unlike ordinary transient failures.
PERMANENT_MODEL_CODES = frozenset({NOT_FOUND, MODEL_REQUIRES_PAID_PLAN})
# Router model-sync discovery: how long a provider /models listing is reused.
MODEL_LIST_CACHE_TTL_SECONDS = 600.0
MODEL_SYNC_TIMEOUT_SECONDS = 5.0


@dataclass
class ProviderHealth:
    failures: int = 0
    open_until: float = 0.0
    half_open: bool = False
    last_error_code: str | None = None
    cooldown_level: int = 0
    latency_ema_ms: float = 0.0


class ModelRouter:
    def __init__(
        self,
        role_chains: dict[str, list[ProviderEndpoint]],
        cooldown_seconds: int = 900,
        max_cooldown_seconds: int | None = None,
        max_llm_calls_per_run: int = 40,
        max_quota_attempts_per_account: int = 1,
        provider_endpoints: dict[str, ProviderEndpoint] | None = None,
        node_pool: NodePool | None = None,
        hot_reload: bool = False,
        config_path: str | None = None,
        state_db: Any | None = None,
        lan_allowlist: tuple[str, ...] = (),
        rate_limits: RateLimitConfig | None = None,
        auto_sync_models: str = "off",
        model_policy: str = "dynamic-first",
        load_dotenv: bool = True,
        dotenv_path: str = "",
        limit_files: tuple[Path, ...] = (),
        model_quality: ModelQualityConfig | None = None,
        template_limits: dict[str, ProviderLimitConfig] | None = None,
        model_help_db: str = "",
        model_help_routing: bool = False,
        *, clock=None, rng=None,
    ):
        self._clock_override = clock
        self._rng = random if rng is None else rng
        self.role_chains = role_chains
        self.cooldown_seconds = max(1, int(cooldown_seconds))
        self.max_cooldown_seconds = max_cooldown_seconds or max(self.cooldown_seconds * 8, 3600)
        self.max_llm_calls_per_run = max(1, int(max_llm_calls_per_run))
        self.max_quota_attempts_per_account = max(1, int(max_quota_attempts_per_account))
        self.stream_responses = False
        self.provider_endpoints = dict(provider_endpoints or {})
        self.node_pool = node_pool
        self.hot_reload = bool(hot_reload)
        self.config_path = str(config_path) if config_path else None
        self.state_db = state_db
        self.lan_allowlist = lan_allowlist
        self.rate_limits = rate_limits if rate_limits is not None else RateLimitConfig()
        self.model_policy = str(model_policy or "dynamic-first").strip().lower()
        self.auto_sync_models = str(auto_sync_models or "off").strip().lower()
        self.load_dotenv = bool(load_dotenv)
        self.dotenv_path = str(dotenv_path or "")
        self._quota = RateLimitTracker(
            state_db if callable(getattr(state_db, "reserve_quota", None)) else None,
            clock=clock,
        )
        self._restored_quota_keys: set[tuple[str, str, str]] = set()
        self.model_quality = model_quality if model_quality is not None else ModelQualityConfig()
        self.model_help_db = str(model_help_db or "")
        self.model_help_routing = bool(model_help_routing)
        self._model_help_tags_cache: dict[tuple[str, str], tuple[float, set[str]]] = {}
        self.provider_configs = {}
        self.api_budgets = ApiBudgetConfig()
        self.response_tokens: dict[str, int | None] = {}
        self._limit_files = limit_files
        self._limit_catalog = self._make_limit_catalog(self.rate_limits, template_limits)
        self._state_lock = RLock()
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
        self._model_sync_suggested_at: dict[tuple[str, str, str], float] = {}
        self._model_list_cache: dict[tuple[str, str], tuple[float, list[str]]] = {}
        self._model_digest_cache: dict[tuple[str, str], tuple[float, str]] = {}
        self._stale_model_warned: set[tuple[str, str, str]] = set()
        # Models that have succeeded in a real call are trusted even if missing
        # from /models listing (some providers omit callable models from listings).
        self._verified_model_calls: set[tuple[str, str, str]] = set()
        self._load_persisted_health()

    @property
    def _clock(self):
        return time if self._clock_override is None else self._clock_override

    @classmethod
    def from_config(cls, config: AgentConfig, *, limit_files: tuple[Path, ...] = ()) -> ModelRouter:
        providers = {
            name: ProviderEndpoint(
                name=p.name,
                base_url=p.base_url,
                model=p.model,
                configured_model=p.model,
                api_key_env=p.api_key_env,
                api_key_optional=bool(getattr(p, "api_key_optional", False)),
                timeout=p.timeout,
                max_ctx=int(getattr(p, "max_ctx", 4096)),
                supports_tools=bool(getattr(p, "supports_tools", False)),
                supports_json_mode=getattr(p, "supports_json_mode", None),
                tier=str(getattr(p, "tier", "paid") or "paid"),
                cost_in=float(getattr(p, "cost_in", 0.0)),
                cost_out=float(getattr(p, "cost_out", 0.0)),
                lan_allowlist=config.lan_allowlist,
                extra_body=dict(getattr(p, "extra_body", {}) or {}),
                num_ctx=p.num_ctx,
                error_policy=config.provider_error_policies.get(name),
                provider_type=str(getattr(p, "provider_type", "") or ""),
                api_version=str(getattr(p, "api_version", "") or ""),
                deployment_id=str(getattr(p, "deployment_id", "") or ""),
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
                if any(provider.quota for provider in config.providers.values()):
                    raise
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

        router = cls(
            role_chains=role_chains,
            cooldown_seconds=config.cooldown_seconds,
            max_cooldown_seconds=getattr(config, "max_cooldown_seconds", None),
            max_llm_calls_per_run=getattr(config, "max_llm_calls_per_run", 40),
            max_quota_attempts_per_account=getattr(config, "max_quota_attempts_per_account", 1),
            provider_endpoints=providers,
            node_pool=node_pool,
            hot_reload=bool(getattr(config, "hot_reload", False)),
            config_path=str(getattr(config, "config_path", "") or "") or None,
            state_db=state_db,
            lan_allowlist=config.lan_allowlist,
            rate_limits=config.rate_limits,
            limit_files=limit_files,
            template_limits=config.template_limits,
            model_quality=config.model_quality,
            auto_sync_models=str(getattr(config, "auto_sync_models", "off") or "off"),
            model_policy=str(getattr(config, "model_policy", "dynamic-first") or "dynamic-first"),
            load_dotenv=bool(getattr(config, "load_dotenv", True)),
            dotenv_path=str(getattr(config, "dotenv_path", "") or ""),
            model_help_db=str(getattr(config, "model_help_db", "") or ""),
            model_help_routing=bool(getattr(config, "model_help_routing", False)),
        )
        router.provider_configs = dict(config.providers)
        router.api_budgets = config.api_budgets
        router.response_tokens = {"planner": config.planner_response_tokens, "coder": config.coder_response_tokens}
        router.response_tokens.update(
            (role, settings.response_tokens)
            for role, settings in config.role_settings.items()
            if settings.response_tokens is not None
        )
        router.stream_responses = bool(getattr(config, "stream_responses", False))
        return router

    def _make_limit_catalog(
        self, policy: RateLimitConfig, template_limits: dict[str, ProviderLimitConfig] | None = None,
    ) -> ProviderRateLimitStore | None:
        if not (policy.use_provider_files or self._limit_files or template_limits):
            return None
        return ProviderRateLimitStore.from_settings(
            asdict(policy), config_dir=get_global_config_path().parent,
            override_files=self._limit_files,
            template_overrides=template_limits,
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
            catalog = self._make_limit_catalog(new_config.rate_limits, new_config.template_limits)
        except Exception as e:
            record_event("config_reload_failed", path=str(p), error=str(e)[:200], error_type=type(e).__name__)
            return False

        # Rebuild provider/role/pool state; preserve health and run budgets.
        providers = {
            name: ProviderEndpoint(
                name=pc.name,
                base_url=pc.base_url,
                model=pc.model,
                configured_model=pc.model,
                api_key_env=pc.api_key_env,
                timeout=pc.timeout,
                max_ctx=int(getattr(pc, "max_ctx", 4096)),
                supports_tools=bool(getattr(pc, "supports_tools", False)),
                supports_json_mode=getattr(pc, "supports_json_mode", None),
                tier=str(getattr(pc, "tier", "paid") or "paid"),
                cost_in=float(getattr(pc, "cost_in", 0.0)),
                cost_out=float(getattr(pc, "cost_out", 0.0)),
                lan_allowlist=new_config.lan_allowlist,
                extra_body=dict(getattr(pc, "extra_body", {}) or {}),
                num_ctx=pc.num_ctx,
                error_policy=new_config.provider_error_policies.get(name),
                provider_type=str(getattr(pc, "provider_type", "") or ""),
                api_version=str(getattr(pc, "api_version", "") or ""),
                deployment_id=str(getattr(pc, "deployment_id", "") or ""),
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
        self.provider_configs = dict(new_config.providers)
        self.api_budgets = new_config.api_budgets
        self.response_tokens = {"planner": new_config.planner_response_tokens, "coder": new_config.coder_response_tokens}
        self.response_tokens.update(
            (role, settings.response_tokens)
            for role, settings in new_config.role_settings.items()
            if settings.response_tokens is not None
        )
        self.node_pool = node_pool
        self.lan_allowlist = new_config.lan_allowlist
        self.rate_limits = new_config.rate_limits
        self.model_quality = new_config.model_quality
        self._limit_catalog = catalog
        self._parser_cache.clear()
        self.cooldown_seconds = max(1, int(getattr(new_config, "cooldown_seconds", self.cooldown_seconds)))
        self.max_cooldown_seconds = int(getattr(new_config, "max_cooldown_seconds", self.max_cooldown_seconds))
        self.max_llm_calls_per_run = max(1, int(getattr(new_config, "max_llm_calls_per_run", self.max_llm_calls_per_run)))
        self.max_quota_attempts_per_account = max(1, int(getattr(new_config, "max_quota_attempts_per_account", self.max_quota_attempts_per_account)))
        self.hot_reload = bool(getattr(new_config, "hot_reload", self.hot_reload))
        self.model_policy = str(getattr(new_config, "model_policy", getattr(self, "model_policy", "dynamic-first")) or "dynamic-first").strip().lower()
        self.auto_sync_models = str(getattr(new_config, "auto_sync_models", getattr(self, "auto_sync_models", "off")) or "off").strip().lower()
        self.load_dotenv = bool(getattr(new_config, "load_dotenv", getattr(self, "load_dotenv", True)))
        self.dotenv_path = str(getattr(new_config, "dotenv_path", getattr(self, "dotenv_path", "")) or "")
        self.stream_responses = bool(getattr(new_config, "stream_responses", getattr(self, "stream_responses", False)))
        self.model_help_db = str(getattr(new_config, "model_help_db", getattr(self, "model_help_db", "")) or "")
        self.model_help_routing = bool(getattr(new_config, "model_help_routing", getattr(self, "model_help_routing", False)))
        self._model_help_tags_cache.clear()
        self._config_mtime_ns = mtime_ns
        try:
            reload_global_dotenv_if_changed(enabled=self.load_dotenv, path=self.dotenv_path or None)
        except Exception:
            pass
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
        now_mono = self._clock.monotonic()
        now_wall = self._clock.time()
        for row in rows:
            key = (str(row.provider), str(row.model))
            deadline = float(row.open_until or 0.0)
            if row.last_error_code == LOCAL_CONNECTION_FAILED:
                # Bound cooldowns written by older versions relative to the failure,
                # so restarting the router does not postpone the next attempt.
                last_update = min(float(row.updated_at or 0.0), now_wall)
                deadline = min(deadline, last_update + self._local_reconnect_limit())
            open_until = now_mono + (deadline - now_wall) if deadline > now_wall else 0.0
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
            now_mono = self._clock.monotonic()
            now_wall = self._clock.time()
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
        if self._clock.monotonic() < h.open_until:
            self._cooldowns[key] = h.open_until
        else:
            self._cooldowns.pop(key, None)

    def _is_on_cooldown(self, ep: ProviderEndpoint) -> bool:
        h = self._get_health(ep)
        if ep.is_ollama and h.last_error_code not in PERMANENT_MODEL_CODES and h.last_error_code != LOCAL_CONNECTION_FAILED:
            if h.open_until or h.half_open or h.cooldown_level:
                h.open_until = 0.0
                h.half_open = False
                h.cooldown_level = 0
                self._cooldowns.pop(self._key(ep), None)
                self._persist_provider_health(ep)
            return False
        now = self._clock.monotonic()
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

    def _local_reconnect_limit(self) -> float:
        return max(1.0, min(LOCAL_RECONNECT_MAX_SECONDS, self.max_cooldown_seconds))

    def _compute_cooldown(self, h: ProviderHealth, norm, failure_class: str, *, local: bool = False) -> float:
        if norm.code == LOCAL_CONNECTION_FAILED:
            level = max(0, min(h.cooldown_level, 3))
            return min(LOCAL_RECONNECT_BASE_SECONDS * 2**level, self._local_reconnect_limit())
        if failure_class == PROVIDER_PERMANENT_MODEL:
            # A missing cloud model is permanent until config changes, so keep the
            # long quarantine. A local runtime can be fixed by pulling the model,
            # so cap the cooldown at the configured maximum.
            return float(self.max_cooldown_seconds) if local else 86400.0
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
        return self._backoff_delay(h, base, getattr(norm, "retry_after", None))

    def _backoff_delay(
        self, health: ProviderHealth, base: float, retry_after: float | None, *, growth: bool = True,
    ) -> float:
        level = max(0, health.cooldown_level) if growth else 0
        exp = base * 2**level
        jitter = self._rng.uniform(0.8, 1.2)
        return max(1.0, min(max(exp * jitter, retry_after or 0.0), float(self.max_cooldown_seconds)))

    def _policy_cooldown(
        self, health: ProviderHealth, policy: ErrorPolicyMatch, mode: str, retry_after: float | None,
    ) -> float:
        options = policy.options
        if mode == "none":
            return 0.0
        if mode == "max":
            return float(self.max_cooldown_seconds)
        if mode == "quarantine":
            return 3600.0 * options["quarantine_hours"]
        if mode == "service_wait":
            delay = 3600.0 * options["default_hours"]
            if retry_after is not None:
                delay = retry_after if options.get("retry_after") == "use_capped" else max(delay, retry_after)
            return max(1.0, min(delay, 3600.0 * options["cap_hours"]))
        base = float(self.cooldown_seconds)
        if "base_clamp_seconds" in options:
            floor, ceiling = options["base_clamp_seconds"]
            base = min(max(floor, base), ceiling)
        if "base_max_seconds" in options:
            base = min(base, options["base_max_seconds"])
        if retry_after is not None and options.get("retry_after") == "use_capped":
            return max(1.0, min(retry_after, float(self.max_cooldown_seconds)))
        return self._backoff_delay(health, base, retry_after, growth=options.get("backoff_growth", True))

    def _resolve_identity(
        self, ep: ProviderEndpoint, *, model_digest: str | None = None,
        response_model: str | None = None, system_fingerprint: str | None = None,
    ):
        if model_digest is None:
            try:
                model_digest = self._model_digest(ep)
            except Exception:
                model_digest = ""
        return resolve_model_identity(
            ep,
            response_model=response_model,
            system_fingerprint=system_fingerprint,
            model_digest=model_digest,
        )

    def _mark_success(
        self, ep: ProviderEndpoint, latency_ms: float | None = None,
        *, model_digest: str | None = None, response_model: str | None = None, system_fingerprint: str | None = None,
    ) -> None:
        try:
            self._verified_model_calls.add((ep.name, ep.base_url, ep.model))
        except Exception:
            pass
        ident = self._resolve_identity(ep, model_digest=model_digest, response_model=response_model, system_fingerprint=system_fingerprint)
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
                db.record_model_stat(
                    provider=ep.name, model=ep.model, success=True, latency_ms=latency_ms,
                    model_digest=ident.model_digest, response_model=ident.response_model, system_fingerprint=ident.system_fingerprint,
                    deployment_id=ident.deployment_id, api_version=ident.api_version,
                )
        except Exception:
            pass

    def _maybe_emit_model_sync_suggestion(self, ep: ProviderEndpoint, norm, failure_class: str) -> None:
        if str(getattr(self, "model_policy", "dynamic-first") or "dynamic-first").strip().lower() == "off":
            return
        mode = str(getattr(self, "auto_sync_models", "off") or "off").strip().lower()
        if mode not in {"suggest", "apply"}:
            return
        if failure_class != PROVIDER_PERMANENT_MODEL:
            return
        now = self._clock.monotonic()
        key = (ep.name, ep.model, failure_class)
        last = self._model_sync_suggested_at.get(key)
        if last is not None and now - last < 300.0:
            return
        self._model_sync_suggested_at[key] = now
        best = None
        try:
            db = getattr(self, "state_db", None)
            if db is not None and hasattr(db, "get_all_model_stats"):
                rows = db.get_all_model_stats()
                candidates = []
                for r in rows:
                    if r.provider != ep.name or r.model == ep.model:
                        continue
                    calls = int(r.calls or 0)
                    successes = int(r.successes or 0)
                    if calls < 5 or successes < 2:
                        continue
                    success_rate = successes / calls if calls else 0.0
                    avg_latency = (r.total_latency_ms / r.latency_count) if r.latency_count else None
                    candidates.append((success_rate, -(avg_latency or 10**9), r.model, calls, successes, avg_latency))
                if candidates:
                    candidates.sort(reverse=True)
                    c = candidates[0]
                    best = {"model": c[2], "calls": c[3], "successes": c[4], "success_rate": round(c[0], 4), "avg_latency_ms": round(c[5], 2) if c[5] is not None else None}
        except Exception:
            best = None
        suggested = (best or {}).get("model")
        confidence = "low" if best else "none"
        evidence = best
        if not suggested:
            # No local stats evidence: ask the provider which models it lists and
            # suggest the closest related one (e.g. qwen2.5-coder:7b when the
            # configured qwen2.5-coder:14b is missing from a local runtime).
            try:
                available = self._available_models(ep)
                candidate = suggest_available_model(ep.model, available)
            except Exception:
                candidate = None
                available = []
            if candidate:
                suggested = candidate
                confidence = "medium"
                evidence = {"source": "provider_models", "available_count": len(available)}
        record_event(
            "model_sync_suggestion",
            provider=ep.name,
            model=ep.model,
            failure_class=failure_class,
            error_code=getattr(norm, "code", None),
            suggested_model=suggested,
            suggestion_confidence=confidence,
            evidence=evidence,
            hint="Run: forgepath providers suggest --suggest --task-class <class> (no config write)",
        )

    def _model_digest(self, ep: ProviderEndpoint) -> str:
        """Best-effort local model digest (Ollama). Cached."""
        if not ep.is_ollama:
            return ""
        cache = getattr(self, "_model_digest_cache", None)
        if cache is None:
            cache = {}
            self._model_digest_cache = cache
        key = (ep.base_url, ep.model)
        now = self._clock.monotonic()
        cached = cache.get(key)
        if cached is not None and now - cached[0] < MODEL_LIST_CACHE_TTL_SECONDS:
            return str(cached[1] or "")
        digest = ""
        try:
            base = ep.base_url.rstrip("/").removesuffix("/v1")
            url = f"{base}/api/show"
            from .utils.safe_local_http import (
                model_local_http_options,
                safe_local_http_post_response,
            )
            local_opts = model_local_http_options(url, tuple(self.lan_allowlist or ()), None)
            resp = safe_local_http_post_response(
                url,
                {"name": ep.model},
                timeout=min(MODEL_SYNC_TIMEOUT_SECONDS, float(getattr(ep, "timeout", 0) or MODEL_SYNC_TIMEOUT_SECONDS)),
                **local_opts,
            )
            data = resp.data if isinstance(resp.data, dict) else {}
            # Ollama /api/show returns details.digest or digest depending on version.
            digest = str(data.get("digest") or (data.get("details") or {}).get("digest") or "")
        except Exception:
            digest = ""
        cache[key] = (now, digest)
        return digest

    def _available_models(self, ep: ProviderEndpoint) -> list[str]:
        """Cached, read-only listing of the provider's ``/models`` ids."""
        key = (ep.base_url, ep.model)
        now = self._clock.monotonic()
        cached = self._model_list_cache.get(key)
        if cached is not None and now - cached[0] < MODEL_LIST_CACHE_TTL_SECONDS:
            return list(cached[1])
        api_key = ""
        env_name = str(getattr(ep, "api_key_env", "") or "").strip()
        if env_name:
            api_key = str(os.environ.get(env_name, "") or "").strip()
        models, _error = fetch_model_ids(
            ep.base_url,
            api_key,
            min(MODEL_SYNC_TIMEOUT_SECONDS, float(getattr(ep, "timeout", 0) or MODEL_SYNC_TIMEOUT_SECONDS)),
            lan_allowlist=tuple(self.lan_allowlist or ()),
        )
        found = list(models or [])
        self._model_list_cache[key] = (now, found)
        return list(found)


    def _mark_failure(
        self, ep: ProviderEndpoint, norm, exc: Exception, latency_ms: float | None = None,
        on_event=None, attempt: int = 0, *, provider_delay: float | None = None,
        error_policy: ErrorPolicyMatch | None = None,
        model_digest: str | None = None, response_model: str | None = None, system_fingerprint: str | None = None,
    ) -> float:
        failure_class = classify_provider_error(norm)
        ident = self._resolve_identity(ep, model_digest=model_digest, response_model=response_model, system_fingerprint=system_fingerprint)
        with self._state_lock:
            health = self._get_health(ep)
            health.failures += 1
            if (norm.code == LOCAL_CONNECTION_FAILED) != (health.last_error_code == LOCAL_CONNECTION_FAILED):
                health.cooldown_level = 0
            health.last_error_code = norm.code
            if latency_ms is not None:
                value = max(0.0, latency_ms)
                health.latency_ema_ms = (
                    value if health.latency_ema_ms <= 0
                    else 0.8 * health.latency_ema_ms + 0.2 * value
                )
            cooldown = 0.0
            cooldown_mode = error_policy.options.get("cooldown") if error_policy else None
            if error_policy is not None and cooldown_mode is not None:
                cooldown = self._policy_cooldown(health, error_policy, cooldown_mode, norm.retry_after)
            elif not ep.is_ollama or norm.code == LOCAL_CONNECTION_FAILED or failure_class == PROVIDER_PERMANENT_MODEL:
                cooldown = (
                    max(0.05, provider_delay) if provider_delay is not None
                    else self._compute_cooldown(health, norm, failure_class, local=ep.is_ollama)
                )
            uses_backoff = cooldown_mode == "transient" if cooldown_mode else failure_class in EXPONENTIAL_COOLDOWN_CLASSES
            if cooldown > 0 and uses_backoff and (error_policy is None or error_policy.options.get("backoff_growth", True)):
                health.cooldown_level = min(health.cooldown_level + 1, 10)
            health.open_until = self._clock.monotonic() + cooldown if cooldown > 0 else 0.0
            health.half_open = False
            failures = health.failures
            self._sync_legacy_cooldown(ep)
            self._persist_provider_health(ep)
        if cooldown > 0:
            record_event(
                "circuit_open",
                provider=ep.name,
                model=ep.model,
                timestamp=self._clock.time(),
                cooldown_seconds=round(cooldown, 2),
                failures=failures,
                error_code=norm.code,
                provider_code=norm.provider_code,
            )
            logger.warning(
                "Provider on cooldown: %s/%s cooldown=%.0fs error=%s failures=%d",
                ep.name, ep.model, cooldown, norm.code, failures,
            )
            detail = f"cooldown={cooldown:.0f}s error={norm.code}"
            if norm.provider_code:
                detail += f" provider_code={norm.provider_code}"
            self._emit_event(on_event, "provider_down", ep, attempt, detail)
        else:
            record_event(
                "provider_error_non_cooldown",
                provider=ep.name,
                model=ep.model,
                failures=failures,
                error_code=norm.code,
            )
        try:
            self._maybe_emit_model_sync_suggestion(ep, norm, failure_class)
        except Exception:
            pass
        self._record_usage("llm_calls_total", 1)
        self._record_usage("llm_calls_failed", 1)
        try:
            db = getattr(self, "state_db", None)
            if db is not None and hasattr(db, "record_model_stat"):
                db.record_model_stat(
                    provider=ep.name,
                    model=ep.model,
                    success=False,
                    latency_ms=latency_ms,
                    error_code=norm.code,
                    failure_class=failure_class,
                    model_digest=ident.model_digest,
                    response_model=ident.response_model,
                    system_fingerprint=ident.system_fingerprint,
                    deployment_id=ident.deployment_id,
                    api_version=ident.api_version,
                )
        except Exception:
            pass
        return cooldown

    # compatibility with old behavior/tests
    def _set_cooldown(self, ep: ProviderEndpoint) -> None:
        if ep.is_ollama:
            return
        h = self._get_health(ep)
        h.cooldown_level = max(1, h.cooldown_level)
        h.open_until = self._clock.monotonic() + float(self.cooldown_seconds)
        h.half_open = False
        self._sync_legacy_cooldown(ep)

    def _normalize_error(self, ep: ProviderEndpoint, exc: Exception):
        if isinstance(exc, ProviderResponseError):
            return exc.normalized
        key = (ep.name, ep.base_url)
        with self._state_lock:
            parser = self._parser_cache.get(key)
            if parser is None:
                config = provider_error_config(ep.name, ep.base_url)
                if self._clock_override is None:
                    parser = ErrorParser(provider=ep.name, config=config)
                else:
                    parser = ErrorParser(provider=ep.name, config=config, clock=self._clock_override)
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
    def _meets_needs(ep: ProviderEndpoint, needs: Needs | None) -> bool:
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

    def _check_and_inc_run_budget(self, local_attempts: int | None = None) -> None:
        ctx = get_current_trace()
        if ctx is None and local_attempts is None:
            return
        rid = ctx.request_id if ctx else None
        count = (local_attempts or 0) + 1
        if rid is not None:
            with self._state_lock:
                count = self._run_call_counts.get(rid, 0) + 1
                self._run_call_counts[rid] = count
                if len(self._run_call_counts) > 1000:
                    for k in list(self._run_call_counts)[:200]:
                        if k != rid:
                            self._run_call_counts.pop(k, None)
        if count > self.max_llm_calls_per_run:
            record_event("budget_exceeded", request_id=rid, limit=self.max_llm_calls_per_run, count=count)
            raise RuntimeError(
                f"LLM call budget exceeded for request ({count} > {self.max_llm_calls_per_run})"
            )

    def _call_provider(self, ep: ProviderEndpoint, api_key: str, messages: list[dict], temperature: float, *, on_text_delta=None, cancel_event=None):
        """Return content, usage, finish reason, HTTP status and quota headers.

        Supports legacy monkeypatches of post_chat_completion.
        """
        use_result_api = post_chat_completion_result is not None and post_chat_completion is _ORIG_POST_CHAT_COMPLETION
        call_fn = post_chat_completion_result if use_result_api else post_chat_completion
        use_stream = use_result_api and bool(getattr(self, "stream_responses", False))
        try:
            kwargs = dict(ep=ep, api_key=api_key, messages=messages, temperature=temperature)
            if use_stream:
                kwargs["stream"] = True
            if on_text_delta is not None and use_result_api:
                kwargs["on_text_delta"] = on_text_delta
            if cancel_event is not None and use_result_api:
                kwargs["cancel_event"] = cancel_event
            out = call_fn(**kwargs)
        except TypeError as te:
            if any(k in str(te) for k in ("on_text_delta", "stream", "cancel_event")) and (use_stream or on_text_delta is not None or cancel_event is not None):
                kwargs2 = dict(ep=ep, api_key=api_key, messages=messages, temperature=temperature)
                if use_stream and "stream" not in str(te):
                    kwargs2["stream"] = True
                try:
                    out = call_fn(**kwargs2)
                except TypeError as te2:
                    te = te2
                else:
                    te = None
            if te is not None and "messages" not in str(te):
                raise te
            if te is not None:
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
                out.content,
                usage if isinstance(usage, dict) else None,
                str(finish_reason) if finish_reason is not None else None,
                getattr(out, "http_status", None),
                getattr(out, "rate_limit_headers", {}),
                getattr(out, "response_model", None),
                getattr(out, "system_fingerprint", None),
            )
        if isinstance(out, tuple) and len(out) >= 1:
            usage = out[1] if len(out) > 1 and isinstance(out[1], dict) else None
            finish_reason = out[2] if len(out) > 2 and isinstance(out[2], str) else None
            return out[0], usage, finish_reason, None, {}, None, None
        return out, None, None, None, {}, None, None

    @staticmethod
    def _quota_key(ep: ProviderEndpoint, api_key: str) -> tuple[str, str, str]:
        scope_id = sha256(
            f"{ep.name}\0{ep.base_url.rstrip('/')}\0{api_key}".encode()
        ).hexdigest()
        return ep.name, ep.model, scope_id

    def _restore_quota(self, key: tuple[str, str, str]) -> None:
        read = getattr(self.state_db, "load_quota_limits", None)
        if read is None:
            return
        with self._state_lock:
            if key in self._restored_quota_keys:
                return
            provider, model, scope_id = key
            try:
                rows = read(provider=provider, model=model)
            except (OSError, sqlite3.Error):
                logger.debug("Could not load persisted rate limits", exc_info=True)
                return
            now = self._clock.time()
            windows = tuple(
                ("requests", QuotaWindow(row.limit, row.remaining, row.reset_at, row.period_seconds))
                for row in rows
                if row.scope_id == scope_id and row.source == "response_header"
                and row.dimension == "requests" and row.period_seconds in (60, 86400)
                and row.observed_at is not None and row.observed_at <= now
                and row.reset_at is not None and row.reset_at > now
            )
            if windows:
                empty = (QuotaWindow(None, None, None),) * len(DIMENSIONS)
                self._quota.observe(key, QuotaSnapshot(now, empty, None, windows), float("-inf"))
            self._restored_quota_keys.add(key)

    def _persist_quota(
        self, ep: ProviderEndpoint, snapshot: QuotaSnapshot, quota_key: tuple[str, str, str],
    ) -> None:
        if self.state_db is None:
            return
        windows = snapshot.observed_windows()
        if not windows:
            return
        scope_id = quota_key[2]
        rows = [
            QuotaLimitRow(
                ep.name, ep.model, "unknown", scope_id, dimension, window.period_seconds,
                window.limit, window.remaining, window.reset, "response_header", snapshot.observed_at,
            )
            for dimension, window in windows
        ]
        try:
            self.state_db.save_quota_limits(rows)
        except Exception as exc:
            record_event(
                "quota_state_write_error", provider=ep.name, model=ep.model,
                error_type=type(exc).__name__,
            )

    def record_candidate_quality(
        self, provider: str, model: str, mode: str, *, passed: bool,
        retries: int, duration_ms: float, run_id: str,
        model_identity: str = "",
    ) -> None:
        if not provider or not model or mode not in QUALITY_MODES or self.model_quality.mode == "off":
            return
        write = getattr(self.state_db, "record_model_quality", None)
        if write is None:
            return
        source, task_class = quality_context()
        try:
            from .prompts import PROMPT_VERSION

            write(run_id=run_id, provider=provider, model=model, source=source, task_class=task_class,
                  mode=mode, passed=passed, retries=retries, duration_ms=duration_ms,
                  prompt_version=PROMPT_VERSION, model_identity=model_identity)
        except (OSError, sqlite3.Error):
            logger.debug("Could not record model quality", exc_info=True)

    def _model_help_tags(self, provider: str, model: str) -> set[str]:
        if not self.model_help_routing or not self.model_help_db:
            return set()
        key = (str(provider), str(model))
        now = self._clock.time()
        cached = self._model_help_tags_cache.get(key)
        if cached and (now - cached[0]) < 30.0:
            return set(cached[1])
        db_path = Path(self.model_help_db).expanduser()
        if not db_path.is_file():
            return set()
        tags: set[str] = set()
        try:
            conn = sqlite3.connect(str(db_path))
            try:
                for table in ("model_tags", "automatic_model_tags"):
                    try:
                        rows = conn.execute(
                            f"SELECT tag FROM {table} WHERE provider = ? AND model = ?",
                            (key[0], key[1]),
                        ).fetchall()
                    except sqlite3.Error:
                        continue
                    for row in rows:
                        if row and isinstance(row[0], str) and row[0].strip():
                            tags.add(row[0].strip())
            finally:
                conn.close()
        except Exception:
            logger.debug("Could not read model help tags", exc_info=True)
            return set()
        self._model_help_tags_cache[key] = (now, set(tags))
        return tags

    def _model_help_score(self, ep: ProviderEndpoint, prefer_tags: tuple[str, ...] | list[str] | None) -> float:
        """Soft bonus/penalty from help DB tags. Never overrides explicit exclusions."""
        tags = self._model_help_tags(ep.name, ep.model)
        if not tags:
            return 0.0
        score = 0.0
        pref = {str(t).strip().lower() for t in (prefer_tags or []) if str(t).strip()}
        # Role/preference tags: small bonus when requested tags match.
        for wanted in pref:
            if wanted in tags:
                score += 0.15
            if f"role:{wanted}" in tags:
                score += 0.2
        # Generic soft hints.
        if "fast" in tags:
            score += 0.05
        if "slow" in tags:
            score -= 0.05
        if "reasoning" in tags and ("reasoning" in pref or "planner" in pref):
            score += 0.1
        if "coding" in tags and ("coder" in pref or "coding" in pref):
            score += 0.1
        if "long_context" in tags and ("long_context" in pref or "long-context" in pref):
            score += 0.1
        # Avoid obvious mismatches only as a mild penalty.
        if "embedding" in tags or "rerank" in tags or "image" in tags or "tts" in tags or "stt" in tags:
            score -= 0.2
        return score

    def _model_quality_rows(self, task_class: str, mode: str) -> dict[tuple[str, str], dict[str, ModelQuality]]:
        read = getattr(self.state_db, "load_model_quality", None)
        if read is None:
            return {}
        try:
            rows = read(task_class, mode)
        except (OSError, sqlite3.Error):
            logger.debug("Could not read model quality", exc_info=True)
            return {}
        grouped: dict[tuple[str, str], dict[str, ModelQuality]] = {}
        for stats in rows:
            grouped.setdefault((stats.provider, stats.model), {})[stats.source] = stats
        return grouped

    def _quota_rank(
        self, ep: ProviderEndpoint, policy: RateLimitConfig, priority: float,
    ) -> tuple[bool, bool, float]:
        api_key = os.environ.get(ep.api_key_env, "") if ep.api_key_env else "ollama"
        key = self._quota_key(ep, api_key)
        self._restore_quota(key)
        hint = self._quota.hint(key, policy)
        with self._state_lock:
            health = self._health.get(self._key(ep))
            latency = health.latency_ema_ms if health else 0.0
        cost = ep.cost_in + ep.cost_out
        score = (
            hint.headroom + policy.priority_weight * priority
            - policy.cost_weight * (1 - 1 / (cost + 1))
            - policy.latency_weight * latency / (latency + 1000)
            - policy.reset_weight * hint.reset_penalty
        )
        return hint.long_exhausted or hint.wait_seconds > 0, hint.below_reserve, -score

    def _resolve_role_specific_endpoint(self, role: str, hint: RoleHint) -> ProviderEndpoint | None:
        if not hint or (not hint.provider and not hint.model):
            return None
        # Explicit provider takes precedence
        if hint.provider:
            ep = self.provider_endpoints.get(hint.provider)
            if ep is None:
                return None
            if hint.model and hint.model != ep.model:
                config = self.provider_configs.get(hint.provider)
                if not getattr(config, "model_switching_static", False) or hint.model in config.models:
                    ep = replace(ep, model=hint.model)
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
        role_hint: RoleHint | None = None,
        needs: Needs | None = None,
        validator=None,
        on_event=None,
        output_kind: str = "text",
        guard_schema: dict | None = None,
        exclude_providers: set[str] | list[str] | None = None,
        *,
        quality_mode: str | None = None,
        context_budget: bool = False,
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
            quality_mode=quality_mode,
            context_budget=context_budget,
        )

    async def complete_async(
        self, role: str, system_prompt: str, user_prompt: str, temperature: float = 0.1, **kwargs,
    ) -> ChatResponse:
        return await self.complete_messages_async(
            role,
            [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}],
            temperature=temperature,
            **kwargs,
        )

    async def complete_messages_async(
        self, role: str, messages: list[dict], temperature: float = 0.1, **kwargs,
    ) -> ChatResponse:
        """Run the existing HTTP transport and routing without blocking the event loop."""
        cancel = Event()
        try:
            return await asyncio.to_thread(
                self.complete_messages, role, messages, temperature, _cancel=cancel, **kwargs,
            )
        finally:
            cancel.set()

    @staticmethod
    def _scrub_messages_for_model(messages: list[dict]) -> list[dict]:
        scrubbed: list[dict] = []
        for m in messages or []:
            if not isinstance(m, dict):
                scrubbed.append(m)
                continue
            mm = dict(m)
            c = mm.get("content")
            if isinstance(c, str):
                mm["content"] = scrub_secret_text(c)
            elif isinstance(c, list):
                new_c = []
                for part in c:
                    if isinstance(part, dict) and isinstance(part.get("text"), str):
                        np = dict(part)
                        np["text"] = scrub_secret_text(np["text"])
                        new_c.append(np)
                    else:
                        new_c.append(part)
                mm["content"] = new_c
            scrubbed.append(mm)
        return scrubbed

    def complete_messages(
        self,
        role: str,
        messages: list[dict],
        temperature: float = 0.1,
        role_hint: RoleHint | None = None,
        needs: Needs | None = None,
        validator=None,
        on_event=None,
        output_kind: str = "text",
        guard_schema: dict | None = None,
        exclude_providers: set[str] | list[str] | None = None,
        use_node_pool: bool = True,
        *,
        quality_mode: str | None = None,
        quality_run_id: str | None = None,
        context_budget: bool = False,
        _cancel: Event | None = None,
        on_text_delta=None,
    ) -> ChatResponse:
        # Keys: reload .env when changed (cheap mtime check, override only dotenv-managed keys).
        try:
            reload_global_dotenv_if_changed(
                enabled=bool(getattr(self, "load_dotenv", True)),
                path=str(getattr(self, "dotenv_path", "") or "") or None,
            )
        except Exception:
            pass
        messages_builder = messages if callable(messages) else None
        if messages_builder is None:
            messages = self._scrub_messages_for_model(messages)
        # Config: opt-in via agent.hot_reload. Reload at request boundary only when
        # no traced run is active, so an in-progress run keeps its starting settings.
        with self._state_lock:
            if self.hot_reload:
                try:
                    if get_current_trace() is None:
                        self._reload_config_if_changed()
                except Exception:
                    pass
            candidates = list(self.role_chains.get(role) or [])
            policy = self.rate_limits
            catalog = self._limit_catalog
            quality_policy = self.model_quality
            pool = self.node_pool if use_node_pool else None
            preferred = self._resolve_role_specific_endpoint(role, role_hint) if role_hint else None
            lan_allowlist = self.lan_allowlist
            provider_configs = dict(getattr(self, "provider_configs", {}) or {})
            response_tokens = self.response_tokens.get(role)
            api_budgets = self.api_budgets
            budget_ledger = getattr(self.state_db, "api_budgets", None)
        trace = get_current_trace()
        api_budget_run_id = trace.request_id if trace else (
            uuid4().hex if api_budgets.project_id is not None else ""
        )
        if not candidates and not (pool and any(
            not slot.node.role or slot.node.role == role for slot in pool.slots.values()
        )):
            raise ValueError(f"Unknown role: {role}")

        excluded = {str(x) for x in (exclude_providers or []) if str(x)}

        # Optional same-provider model switching: prefer dynamic /models list,
        # fall back to statically configured models when dynamic listing fails.
        expanded: list[ProviderEndpoint] = []
        seen: set[tuple[str, str, str]] = set()
        for ep in candidates:
            pcfg = provider_configs.get(ep.name)
            dynamic_models: list[str] = []
            if self.model_policy == "dynamic-first" and not getattr(pcfg, "model_switching_static", False):
                try:
                    dynamic_models = [
                        str(m).strip() for m in self._available_models(ep)
                        if str(m).strip() and _is_likely_chat_model_name(str(m))
                    ]
                except Exception:
                    dynamic_models = []

            # GFI-A4: detect stale configured model before first request when dynamic list is available.
            configured_ep = ep
            stale_replacement: str | None = None
            if dynamic_models and not model_in_list(ep.model, dynamic_models):
                stale_key = (ep.name, ep.base_url, ep.model)
                verified_call = stale_key in getattr(self, "_verified_model_calls", set())
                suggested = None if verified_call else suggest_available_model(ep.model, dynamic_models)
                if stale_key not in self._stale_model_warned:
                    self._stale_model_warned.add(stale_key)
                    record_event(
                        "stale_model_detected",
                        provider=ep.name,
                        configured_model=ep.model,
                        suggested_model=suggested,
                        available_count=len(dynamic_models),
                        policy=self.model_policy,
                        listed_unverified=verified_call,
                        direct_call_verified=verified_call,
                    )
                    if verified_call:
                        logger.info(
                            "Configured model missing from provider model list but previously succeeded in this run; keeping configured model: %s/%s (policy=%s)",
                            ep.name, ep.model, self.model_policy,
                        )
                    elif suggested and self.model_policy == "dynamic-first":
                        logger.warning(
                            "Configured model not found in provider model list; using available model before first request: %s/%s -> %s (policy=%s)",
                            ep.name, ep.model, suggested, self.model_policy,
                        )
                    else:
                        logger.info(
                            "Configured model not found in provider model list; keeping configured model (listed_unverified): %s/%s (suggested=%s, policy=%s)",
                            ep.name, ep.model, suggested or "-", self.model_policy,
                        )
                if (not verified_call) and self.model_policy == "dynamic-first" and suggested:
                    stale_replacement = suggested

            if stale_replacement:
                repl_key = (ep.name, ep.base_url, stale_replacement)
                if repl_key not in seen:
                    expanded.append(replace(ep, model=stale_replacement))
                    seen.add(repl_key)
                # Keep configured stale model as fallback after replacement.
                key = (ep.name, ep.base_url, ep.model)
                if key not in seen:
                    expanded.append(configured_ep)
                    seen.add(key)
            else:
                key = (ep.name, ep.base_url, ep.model)
                if key not in seen:
                    expanded.append(configured_ep)
                    seen.add(key)

            if not pcfg or not bool(getattr(pcfg, "model_switching", False)):
                continue
            alternates = dynamic_models if dynamic_models else [
                str(m) for m in (getattr(pcfg, "models", []) or [])
                if str(m).strip() and _is_likely_chat_model_name(str(m))
            ]
            for model_name in alternates:
                if model_name == ep.model:
                    continue
                alt_key = (ep.name, ep.base_url, model_name)
                if alt_key in seen:
                    continue
                alt = replace(ep, model=model_name)
                expanded.append(alt)
                seen.add(alt_key)
        candidates = expanded

        # Defensive: drop obvious non-chat/specialty models (TTS/image/music/embed etc.)
        # even when they appear in configured or provider-supplied candidate lists.
        filtered_non_chat = [ep for ep in candidates if not _is_likely_chat_model_name(ep.model)]
        if filtered_non_chat:
            candidates = [ep for ep in candidates if _is_likely_chat_model_name(ep.model)]
            record_event(
                "model_candidates_filtered_non_chat",
                role=role,
                dropped=[
                    {"provider": ep.name, "model": ep.model}
                    for ep in filtered_non_chat[:20]
                ],
                dropped_count=len(filtered_non_chat),
            )

        if needs is not None:
            candidates = [ep for ep in candidates if self._meets_needs(ep, needs)]
        chain_meets_needs = bool(candidates)
        if excluded:
            candidates = [ep for ep in candidates if ep.name not in excluded]

        quality_source, task_class = quality_context()
        quality_enabled = role == "coder" and quality_mode in QUALITY_MODES and quality_policy.mode != "off"
        quality_rows = self._model_quality_rows(task_class, quality_mode) if quality_enabled else {}
        quality_rank = quality_enabled and quality_policy.mode == "rank" and quality_source == "live"
        if quality_enabled and quality_run_id is None:
            quality_run_id = uuid4().hex

        def _quality(ep: ProviderEndpoint) -> tuple[float, bool]:
            score, prune = selection_score(
                quality_rows.get((ep.name, ep.model), {}),
                quality_mode,
                quality_policy,
                model_key=f"{ep.name}/{ep.model}",
            )
            return score, prune and task_class != "unclassified"

        def _rank(ep: ProviderEndpoint, priority: float) -> tuple[bool, bool, float]:
            blocked, reserve, rank = self._quota_rank(ep, policy, priority) if policy.enabled else (False, False, -priority * 0.1)
            prefer = role_hint.prefer_tags if role_hint else None
            help_bonus = self._model_help_score(ep, prefer)
            return blocked, reserve, rank - 0.25 * _quality(ep)[0] - help_bonus

        if quality_rows:
            ranked_quality = sorted(
                enumerate(candidates), key=lambda item: _rank(item[1], 1 / (item[0] + 1)),
            )
            record_event(
                "model_quality_selection", task_class=task_class, mode=quality_mode,
                source=quality_source, applied=bool(quality_rank),
                candidates=[
                    {"provider": ep.name, "model": ep.model,
                     "quality_score": _quality(ep)[0], "prune_eligible": _quality(ep)[1],
                     "sources": {name: {"samples": row.samples, "score": row.score(quality_mode)}
                                 for name, row in quality_rows.get((ep.name, ep.model), {}).items()}}
                    for _, ep in ranked_quality
                ],
            )

        errors: list[str] = []
        failed_endpoints: set[tuple[str, str, str]] = set()
        retry_at: dict[tuple[str, str, str], float] = {}
        deferred: list[tuple[ProviderEndpoint, str, str | None]] = []
        last_validation_provider: str | None = None
        missing_credentials = False
        blocked_before_request = False
        attempt_no = 0
        effective_temperature = temperature
        if role_hint and role_hint.temperature is not None:
            effective_temperature = float(role_hint.temperature)
        max_attempts_per_model = 2 if validator is not None else 1
        # Account-level quota breaker: insufficient_quota/QUOTA_EXCEEDED means the
        # whole billed account is exhausted, not just one model. Skip other models
        # from the same provider/base_url/api_key in this run to avoid burning the
        # run budget on a hopeless model list.
        quota_blocked_accounts: dict[tuple[str, str], str] = {}
        provider_quota_attempts: dict[tuple[str, str], int] = {}
        max_quota_attempts_per_account = max(1, int(getattr(self, "max_quota_attempts_per_account", 1)))

        def _check_cancelled() -> None:
            if _cancel is not None and _cancel.is_set():
                raise asyncio.CancelledError

        def _set_call_usage(span, usage) -> None:
            if not isinstance(usage, dict):
                return
            in_tokens = parse_token_count(usage.get("prompt_tokens", usage.get("input_tokens")))
            out_tokens = parse_token_count(usage.get("completion_tokens", usage.get("output_tokens")))
            span.set_usage(input_tokens=in_tokens, output_tokens=out_tokens)
            if in_tokens is not None:
                self._record_usage("tokens_input_total", in_tokens)
            if out_tokens is not None:
                self._record_usage("tokens_output_total", out_tokens)

        def _attempt(
            ep: ProviderEndpoint, selection_path: str, *,
            pool_slot: NodeSlot | None = None, allow_reserve: bool = False,
        ) -> ChatResponse | None:
            nonlocal attempt_no, last_validation_provider, missing_credentials, blocked_before_request
            _check_cancelled()
            node = pool_slot.node if pool_slot is not None else None
            node_name = node.name if node is not None else None
            if ep.name in excluded:
                errors.append(f"{ep.name}/{ep.model}: excluded (content-failure escalation)")
                record_event("provider_excluded_skip", role=role, provider=ep.name, model=ep.model, selection_path=selection_path)
                self._emit_event(on_event, "provider_excluded", ep, attempt_no, "excluded")
                return None
            api_key = "ollama"
            if ep.api_key_env:
                api_key = os.environ.get(ep.api_key_env, "")
                if not api_key:
                    if bool(getattr(ep, "api_key_optional", False)):
                        api_key = ""
                        record_event(
                            "provider_api_key_optional_unset",
                            role=role,
                            provider=ep.name,
                            model=ep.model,
                            selection_path=selection_path,
                            node=node_name,
                            api_key_env=ep.api_key_env,
                        )
                    else:
                        missing_credentials = True
                        errors.append(f"{ep.name}: environment variable {ep.api_key_env} is missing")
                        record_event("provider_missing_api_key_skip", role=role, provider=ep.name, model=ep.model,
                                     selection_path=selection_path, node=node_name)
                        self._emit_event(on_event, "missing_api_key", ep, attempt_no, ep.api_key_env)
                        return None

            endpoint_key = (ep.base_url.rstrip("/"), ep.model, api_key)
            account_scope = (ep.base_url.rstrip("/"), api_key)
            quota_reason = quota_blocked_accounts.get(account_scope)
            if quota_reason is not None:
                blocked_before_request = True
                failed_endpoints.add(endpoint_key)
                errors.append(f"{ep.name}/{ep.model}: skipped ({quota_reason} for same provider account)")
                record_event(
                    "provider_account_quota_skip",
                    role=role,
                    provider=ep.name,
                    model=ep.model,
                    selection_path=selection_path,
                    node=node_name,
                    reason=quota_reason,
                )
                self._emit_event(on_event, "account_quota_skip", ep, attempt_no, quota_reason)
                return None
            if endpoint_key in failed_endpoints:
                return None
            quota_key = self._quota_key(ep, api_key)
            if policy.enabled:
                self._restore_quota(quota_key)
            is_mistral = provider_error_config(ep.name, ep.base_url) is MISTRAL
            with self._state_lock:
                cooling_down = self._is_on_cooldown(ep)
                health = self._get_health(ep)
                health_until = health.open_until
                cooling_for_rate_limit = health.last_error_code in {
                    RATE_LIMIT_EXCEEDED, CONCURRENCY_LIMIT_EXCEEDED,
                }
            if policy.enabled:
                quota = self._quota.hint(quota_key, policy)
                if quota.long_exhausted and not cooling_down:
                    blocked_before_request = True
                    failed_endpoints.add(endpoint_key)
                    retry_at.pop(endpoint_key, None)
                    errors.append(f"{ep.name}/{ep.model}: zero or monthly quota exhausted")
                    record_event(
                        "provider_rate_limit_skip", role=role, provider=ep.name, model=ep.model,
                        selection_path=selection_path, reason="zero_or_monthly_quota", node=node_name,
                    )
                    self._emit_event(on_event, "cooldown_skip", ep, attempt_no, "zero or monthly quota exhausted")
                    return None
                now = self._clock.monotonic()
                ready = max(now + quota.wait_seconds, health_until)
                if ready > now and (not cooling_down or cooling_for_rate_limit):
                    blocked_before_request = True
                    retry_at[endpoint_key] = max(retry_at.get(endpoint_key, 0.0), ready)
                    errors.append(f"{ep.name}/{ep.model}: rate limit exhausted")
                    record_event(
                        "provider_rate_limit_skip", role=role, provider=ep.name, model=ep.model,
                        selection_path=selection_path, wait_seconds=ready - now, node=node_name,
                        meta={"node_next_attempt_at": self._clock.time() + (ready - now)},
                    )
                    self._emit_event(on_event, "cooldown_skip", ep, attempt_no, "rate limit exhausted")
                    return None
                if quota.below_reserve and not (cooling_down or allow_reserve):
                    deferred.append((ep, selection_path, node_name))
                    return None
            if cooling_down:
                blocked_before_request = True
                failed_endpoints.add(endpoint_key)
                errors.append(f"{ep.name}/{ep.model}: on cooldown")
                record_event(
                    "provider_cooldown_skip",
                    role=role,
                    provider=ep.name,
                    model=ep.model,
                    selection_path=selection_path,
                    node=node_name,
                )
                self._emit_event(on_event, "cooldown_skip", ep, attempt_no, "cooldown")
                return None

            configured_windows = catalog.request_windows(ep.name, ep.tier, ep.model, quota_key) if catalog else []
            rpm_window = None
            if node is not None and node.rpm_limit is not None and node.rpm_limit >= 0:
                # The node's RPM window is shared by all models served by that node.
                rpm_window = (("node-rpm", node.name, quota_key[2]), 60, node.rpm_limit)
                configured_windows = [*configured_windows, rpm_window]

            def node_rpm_status() -> dict:
                if rpm_window is None:
                    return {}
                remaining, next_at = self._quota.request_window_status(rpm_window)
                db_path = getattr(self.state_db, "path", None) if self._quota.shared_requests else None
                return {
                    "node_rpm_remaining": remaining,
                    "node_rpm_next_at": next_at,
                    "node_rpm_scope": json.dumps(rpm_window[0]) if db_path is not None else None,
                    "node_rpm_db": str(Path(db_path).resolve()) if db_path is not None else None,
                }

            profile = provider_configs.get(ep.name)
            quota_config = getattr(profile, "quota", {})
            budgets = []
            budget_key = quota_key
            multiplier = 1.0
            if quota_config:
                configured_windows = list(configured_windows)
                for field, period in (("rpm", 60), ("rpd", 86400)):
                    if field in quota_config:
                        configured_windows.append((quota_key, period, quota_config[field]))
                multiplier = quota_config.get("multipliers", {}).get(ep.model, 1.0)
                pool_name = quota_config.get("budget_pool")
                budget_key = (pool_name, "", sha256(api_key.encode()).hexdigest()) if pool_name else quota_key
                for field, period in (("tpm", 60), ("tpd", 86400)):
                    if field in quota_config:
                        budgets.append((budget_key, period, quota_config[field]))
            request_endpoint = ep
            if output_kind == "edit_json" and (ep.is_ollama or ep.supports_json_mode is True):
                extra_body = {"response_format": {"type": "json_object"}, **ep.extra_body}
                request_endpoint = replace(ep, extra_body=extra_body)
            repair_messages: list[dict] = []
            output_reserve = 0
            input_limit = 0
            context_window_source = None
            response_reserve_source = None
            budget_profile = node if node is not None else profile
            model_reserve = getattr(budget_profile, "model_response_tokens", {}).get(role, {}).get(ep.model)
            gtk4_override = getattr(budget_profile, "gtk4_model_context_windows", {}).get(ep.model)
            budget_enabled = (
                context_budget or gtk4_override is not None
                or model_reserve is not None or response_tokens is not None
            )
            if budget_enabled:
                model_setting = getattr(profile, "model_context_windows", {}).get(ep.model)
                service_default = ep.max_ctx
                local_engine = ep.num_ctx
                if model_setting is not None:
                    window = model_setting
                    source = "model_setting"
                else:
                    window = service_default
                    source = "service_default"
                if local_engine is not None and local_engine < window:
                    window = local_engine
                    source = "local_engine"
                extra = dict(request_endpoint.extra_body)
                output_key = "max_completion_tokens" if "max_completion_tokens" in extra else "max_tokens"
                configured = extra.get(output_key)
                response_reserve_source = "provider_default"
                if model_reserve is not None:
                    configured = model_reserve
                    response_reserve_source = "model_role_override"
                elif response_tokens is not None:
                    configured = response_tokens
                    response_reserve_source = "role_default"
                has_configured_reserve = type(configured) is int and configured > 0
                keep_input_budget = gtk4_override is not None or (
                    response_reserve_source == "role_default" and has_configured_reserve
                )
                default_reserve = 1024 if role == "planner" else 4096
                output_reserve = min(default_reserve, max(1, window // 4))
                if has_configured_reserve:
                    output_reserve = configured if keep_input_budget else min(configured, max(1, window - 1))
                else:
                    response_reserve_source = "automatic"
                if keep_input_budget:
                    input_limit = window
                    if gtk4_override is not None:
                        input_limit = gtk4_override
                        source = "gtk4_override"
                    window = input_limit + output_reserve
                    if ep.is_ollama:
                        request_endpoint = replace(request_endpoint, num_ctx=window)
                else:
                    input_limit = window - output_reserve
                context_window_source = {
                    "effective": window,
                    "source": source,
                    "model_setting": model_setting,
                    "service_default": service_default,
                    "local_engine": local_engine,
                    "gtk4_override": gtk4_override,
                }
                extra[output_key] = output_reserve
                if output_key == "max_completion_tokens":
                    extra.pop("max_tokens", None)
                request_endpoint = replace(request_endpoint, extra_body=extra)
            route = ep.tier
            service = node_name if node_name in api_budgets.services else ep.name
            scope = None
            api_rule = None
            if api_budgets.project_id is not None:
                if route in ("paid", "free", "local"):
                    scope = BudgetScope(api_budgets.project_id, service, route)
                    api_rule = api_budgets.services.get(service, {}).get(route)
                if route == "paid" or (api_rule is not None and api_rule.mode == "period"):
                    if not budget_enabled:
                        extra = dict(request_endpoint.extra_body)
                        output_key = "max_completion_tokens" if "max_completion_tokens" in extra else "max_tokens"
                        configured = extra.get(output_key)
                        output_reserve = (
                            configured if type(configured) is int and configured > 0 else
                            min(1024 if role == "planner" else 4096, max(1, ep.max_ctx // 4))
                        )
                        extra[output_key] = output_reserve
                        if output_key == "max_completion_tokens":
                            extra.pop("max_tokens", None)
                        request_endpoint = replace(request_endpoint, extra_body=extra)
            last_latency_ms: float | None = None
            for local_attempt in range(1, max_attempts_per_model + 1):
                _check_cancelled()
                if policy.enabled and local_attempt > 1:
                    quota = self._quota.hint(quota_key, policy)
                    if quota.long_exhausted:
                        failed_endpoints.add(endpoint_key)
                        return None
                    wait_seconds = quota.wait_seconds
                    if wait_seconds > 0:
                        retry_at[endpoint_key] = self._clock.monotonic() + wait_seconds
                        return None
                if messages_builder is not None:
                    built = messages_builder(input_limit, ep.model, ep.name)
                    attempt_messages = [*self._scrub_messages_for_model(built), *repair_messages]
                else:
                    attempt_messages = [*messages, *repair_messages]
                estimated_input_tokens = None
                trimmed_context = None
                if budget_enabled:
                    fitted = fit_context(
                        attempt_messages, input_limit=input_limit, model=ep.model, provider=ep.name,
                    )
                    if fitted is None and len(attempt_messages) > 2:
                        # Last resort for retry loops: keep system + most recent messages.
                        system_msgs = [m for m in attempt_messages if m.get("role") == "system"]
                        tail = [m for m in attempt_messages if m.get("role") != "system"][-2:]
                        compact = [*system_msgs, *tail]
                        fitted = fit_context(
                            compact, input_limit=input_limit, model=ep.model, provider=ep.name,
                        )
                        if fitted is not None:
                            dropped_messages = max(0, len(attempt_messages) - len(compact))
                            attempt_messages = compact
                            record_event(
                                "context_compact_retry",
                                role=role, provider=ep.name, model=ep.model,
                                dropped_messages=dropped_messages,
                                input_limit=input_limit,
                            )
                    if fitted is None:
                        detail = "required prompt exceeds model context budget"
                        errors.append(f"{ep.name}/{ep.model}: {detail}")
                        failed_endpoints.add(endpoint_key)
                        record_event(
                            "provider_context_skip", role=role, provider=ep.name, model=ep.model,
                            input_limit=input_limit, output_reserve=output_reserve,
                            meta={"context_window": window, "response_reserve": output_reserve,
                                  "input_limit": input_limit, "context_window_source": context_window_source,
                                  "response_reserve_source": response_reserve_source},
                        )
                        self._emit_event(on_event, "context_skip", ep, attempt_no, detail)
                        return None
                    attempt_messages, estimated_input_tokens, trimmed_context = fitted
                amount = math.ceil(multiplier * (
                    (estimated_input_tokens if estimated_input_tokens is not None else
                     estimate_messages_tokens(attempt_messages, model=ep.model, provider=ep.name))
                    + quota_config.get("output_token_estimate", output_reserve)
                )) if budgets else 0
                now_wall, now_mono = self._clock.time(), self._clock.monotonic()
                token_windows = [
                    (key, period, limit, now_mono + (period if period == 60 else period - now_wall % period))
                    for key, period, limit in budgets
                ]
                wait, reason, requests, tokens = self._quota.reserve(configured_windows, token_windows, amount)
                if wait:
                    blocked_before_request = True
                    detail = "configured request quota exhausted" if reason == "request_quota" else reason
                    errors.append(f"{ep.name}/{ep.model}: {detail}")
                    shared_db = (
                        getattr(self.state_db, "path", None) if reason == "shared_quota_cooldown" else None
                    )
                    next_attempt_at = self._clock.time() + wait if math.isfinite(wait) else None
                    record_event(
                        "provider_rate_limit_skip", role=role, provider=ep.name, model=ep.model,
                        reason=reason, wait_seconds=wait if math.isfinite(wait) else None,
                        cooldown_until=self._clock.time() + wait if reason == "shared_quota_cooldown" else None,
                        cooldown_db=str(shared_db.resolve()) if shared_db else None,
                        cooldown_scope=json.dumps(budget_key) if shared_db else None,
                        meta={
                            "node_tags": node.display_tags(),
                            "node_rpm_limit": node.rpm_limit,
                            **node_rpm_status(),
                            "node_next_attempt_at": next_attempt_at,
                        } if node is not None else {"node_next_attempt_at": next_attempt_at},
                    )
                    if math.isfinite(wait):
                        retry_at[endpoint_key] = self._clock.monotonic() + wait
                    else:
                        failed_endpoints.add(endpoint_key)
                    return None
                reservation = None
                if api_budgets.project_id is not None:
                    budget_error = "api_budget_unknown_route" if scope is None else "api_budget_state_unavailable"
                    if scope is not None and budget_ledger is not None:
                        input_estimate = estimated_input_tokens
                        if input_estimate is None:
                            input_estimate = estimate_messages_tokens(attempt_messages, model=ep.model, provider=ep.name)
                        estimate_out = output_reserve or min(1024, max(1, ep.max_ctx // 4))
                        try:
                            reservation, budget_error = budget_ledger.reserve(
                                scope, int(now_wall), api_rule, input_tokens=input_estimate,
                                output_tokens=estimate_out, model=ep.model,
                                run_id=api_budget_run_id,
                            )
                        except Exception:
                            self._quota.settle(requests, tokens, unsent=True)
                            raise
                    if budget_error is not None:
                        self._quota.settle(requests, tokens, unsent=True)
                        blocked_before_request = True
                        failed_endpoints.add(endpoint_key)
                        errors.append(f"{ep.name}/{ep.model}: {budget_error}")
                        reset_at = None
                        if api_rule is not None and api_rule.mode == "period" and budget_error in (
                            "api_budget_tokens_exhausted", "api_budget_money_exhausted",
                            "api_budget_period_not_started",
                        ):
                            anchor = api_rule.period_start
                            seconds = api_rule.period_seconds
                            reset_at = anchor if now_wall < anchor else (
                                anchor + ((int(now_wall) - anchor) // seconds + 1) * seconds
                            )
                            retry_at[endpoint_key] = now_mono + (reset_at - now_wall)
                        record_event(
                            "provider_api_budget_skip", role=role, provider=ep.name, model=ep.model,
                            reason=budget_error, route=route, service=service,
                            meta={"failure_code": budget_error, "selection_path": selection_path,
                                  "node_next_attempt_at": reset_at},
                        )
                        self._emit_event(on_event, "budget_skip", ep, attempt_no, budget_error)
                        return None

                def settle_api_budget(usage, *, unsent=False, reservation=reservation, budget_ledger=budget_ledger):
                    if reservation is not None:
                        usage = usage if isinstance(usage, dict) else {}
                        budget_ledger.settle(
                            reservation, unsent=unsent,
                            input_tokens=parse_token_count(usage.get("prompt_tokens", usage.get("input_tokens"))),
                            output_tokens=parse_token_count(usage.get("completion_tokens", usage.get("output_tokens"))),
                            total_tokens=parse_token_count(usage.get("total_tokens")),
                        )

                try:
                    self._check_and_inc_run_budget(attempt_no if policy.enabled else None)
                except Exception:
                    settle_api_budget(None, unsent=True)
                    self._quota.settle(requests, tokens, unsent=True)
                    raise
                attempt_no += 1
                start_perf = self._clock.perf_counter()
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
                    context_window=window if budget_enabled else None,
                    response_reserve=output_reserve if budget_enabled else None,
                    response_reserve_source=response_reserve_source,
                    input_limit=input_limit if budget_enabled else None,
                    estimated_input_tokens=estimated_input_tokens,
                    trimmed_context=trimmed_context,
                    node_tags=node.display_tags() if node is not None else None,
                    node_rpm_limit=node.rpm_limit if node is not None else None,
                    context_window_source=context_window_source,
                    **node_rpm_status(),
                ) as span:
                    try:
                        call_out = self._call_provider(
                            request_endpoint, api_key, attempt_messages, effective_temperature,
                            on_text_delta=on_text_delta,
                            cancel_event=_cancel,
                        )
                        content, usage, finish_reason, status, headers = call_out[:5]
                        settle_api_budget(usage)
                        response_model = call_out[5] if len(call_out) > 5 else None
                        system_fingerprint = call_out[6] if len(call_out) > 6 else None
                        total_tokens = parse_token_count((usage or {}).get("total_tokens"))
                        self._quota.settle(
                            requests, tokens,
                            actual=math.ceil(total_tokens * multiplier) if total_tokens is not None else None,
                        )
                        span.record.meta.update(node_rpm_status())
                        latency_ms = (self._clock.perf_counter() - start_perf) * 1000.0
                        last_latency_ms = latency_ms
                        headers = extract_rate_limit_headers(headers)
                        snapshot = QuotaSnapshot.from_headers(
                            headers, self._clock.time(), endpoint=ep.base_url, mistral=is_mistral,
                        )
                        span.record.http_status = status
                        span.set_rate_limits(snapshot, headers, api_key)
                        if status is not None or headers:
                            self._quota.observe(quota_key, snapshot, start_perf)
                            self._persist_quota(ep, snapshot, quota_key)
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
                        _set_call_usage(span, usage)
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
                            with self._state_lock:
                                self._mark_success(
                                    ep, latency_ms=latency_ms,
                                    response_model=response_model, system_fingerprint=system_fingerprint,
                                )
                            if pool_slot is not None:
                                pool.record_success(pool_slot, latency_ms=latency_ms)
                            span.record.outcome = "success"
                            self._emit_event(on_event, "ok", ep, attempt_no, None)
                            return ChatResponse(
                                content=text,
                                provider_used=ep.name,
                                model_used=ep.model,
                                finish_reason=finish_reason,
                                usage=usage if isinstance(usage, dict) else None,
                                validation_retries=local_attempt - 1,
                            )

                        # API call succeeded but output failed guard/validation; try repair on same endpoint.
                        if quality_enabled:
                            model_identity = resolve_model_identity(ep, response_model=response_model, system_fingerprint=system_fingerprint).identity_key
                            self.record_candidate_quality(
                                ep.name, ep.model, quality_mode, passed=False,
                                retries=local_attempt - 1, duration_ms=latency_ms, run_id=quality_run_id,
                                model_identity=model_identity,
                            )
                        failure_kind = "output_guard" if not guard.ok else "validation"
                        failure_code = guard.error_type.upper() if not guard.ok and guard.error_type else "VALIDATION_FAILED"
                        errors.append(
                            f"{ep.name}/{ep.model}: {failure_kind} rejected the response "
                            f"({failure_code}, attempt {local_attempt}/{max_attempts_per_model})"
                        )
                        span.set_error(
                            error_type="OutputGuardError" if not guard.ok else "ValidationError",
                            error_code=failure_code,
                            http_status=status,
                            outcome="retry" if local_attempt < max_attempts_per_model else "failover",
                        )
                        self._emit_event(on_event, "invalid", ep, attempt_no, failure_code.lower())
                        if local_attempt < max_attempts_per_model:
                            repair_msg = (
                                "The previous response failed validation. "
                                "Return a corrected, self-contained response in the same format. "
                                "Return only the corrected content, with no explanation."
                            )
                            if not guard.ok and effective_kind == "edit_json":
                                repair_msg = scrub_secret_text(edit_json_repair_prompt(
                                    guard.failure_class,
                                    guard.details.get("reason"),
                                ))
                            elif not guard.ok:
                                repair_msg = (
                                    f"The output guard rejected the previous response: {guard.error_type}. "
                                    "Return a corrected, self-contained response in the expected format. "
                                    "Return only the corrected content, with no explanation."
                                )
                            repair_messages.extend([
                                {"role": "assistant", "content": scrub_secret_text(text) if isinstance(text, str) else text},
                                {"role": "user", "content": repair_msg},
                            ])
                            continue

                        with self._state_lock:
                            self._mark_success(
                                ep, latency_ms=last_latency_ms,
                                response_model=response_model, system_fingerprint=system_fingerprint,
                            )
                        if pool_slot is not None:
                            pool.record_success(pool_slot, latency_ms=last_latency_ms)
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
                        if isinstance(e, sqlite3.Error):
                            raise
                        if isinstance(e, ProviderCancelledError) or (_cancel is not None and getattr(_cancel, "is_set", lambda: False)()):
                            settle_api_budget(None, unsent=getattr(e, "request_unsent", False))
                            span.set_error(error_type=type(e).__name__, error_code="CANCELLED", outcome="cancelled")
                            self._emit_event(on_event, "cancelled", ep, attempt_no, "cancelled")
                            raise
                        unsent = getattr(e, "request_unsent", False)
                        latency_ms = (self._clock.perf_counter() - start_perf) * 1000.0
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
                        headers = extract_rate_limit_headers(
                            e.headers if isinstance(e, urllib.error.HTTPError)
                            else getattr(e, "rate_limit_headers", None)
                        )
                        snapshot = QuotaSnapshot.from_headers(
                            headers, self._clock.time(), endpoint=ep.base_url, mistral=is_mistral,
                        )
                        norm = self._normalize_error(ep, e)
                        capacity_error = is_mistral and norm.code == SERVICE_UNAVAILABLE and (
                            norm.provider_code in MISTRAL_CAPACITY_CODES
                            or norm.provider_code == "backend_out_of_capacity"
                        )
                        long_quota = norm.code == RATE_LIMIT_EXCEEDED and snapshot.has_long_exhaustion()
                        if long_quota:
                            norm = replace(norm, code=QUOTA_EXCEEDED, temporary=False, retryable=False)
                        error_policy = None
                        text_misses: list[str] = []
                        parser_paths: dict[str, Any] = {}
                        http_exception = isinstance(e, urllib.error.HTTPError) or getattr(e, "kind", None) == "http_status"
                        if ep.error_policy is not None and (http_exception or isinstance(e, ProviderResponseError)):
                            error_code_header = (
                                extract_error_code_header(e.headers) if isinstance(e, urllib.error.HTTPError)
                                else getattr(e, "error_code_header", None)
                            )
                            candidate, matched_policy = ep.error_policy.apply(
                                norm, http_exception=http_exception, error_code_header=error_code_header,
                                text_misses=text_misses, trace_paths=parser_paths, model=ep.model,
                                request_meta={"role": role, "attempt": attempt_no}, exception_type=type(e).__name__,
                            )
                            # A status-only rule must preserve confirmed capacity and quota signals.
                            if candidate.code == norm.code or not (capacity_error or long_quota):
                                norm, error_policy = candidate, matched_policy
                        failure_class = classify_provider_error(norm)
                        status = (
                            e.code if isinstance(e, urllib.error.HTTPError)
                            else getattr(e, "status_code", None)
                        )
                        if isinstance(e, ProviderResponseError) and status is None:
                            status = norm.response_http_status or norm.http_status
                        payload = norm.details or {}
                        if isinstance(payload.get("response"), dict):
                            payload = payload["response"]
                        error_usage = payload.get("usage")
                        settle_api_budget(error_usage, unsent=unsent)
                        total_tokens = parse_token_count(error_usage.get("total_tokens")) if isinstance(error_usage, dict) else None
                        rejected = total_tokens is None and status in (400, 401, 403, 404, 422)
                        self._quota.settle(
                            requests, tokens, unsent=unsent, rejected=rejected,
                            actual=math.ceil(total_tokens * multiplier) if total_tokens is not None else None,
                        )
                        if tokens and status is None and not unsent and any(entry.uncertain for entry in tokens):
                            span.record.meta["quota_accounting"] = "estimated"
                        _set_call_usage(span, payload.get("usage"))
                        span.set_rate_limits(snapshot, headers, api_key)
                        failed_endpoints.add(endpoint_key)
                        formatted = self._format_error(ep, norm)
                        errors.append(formatted)
                        limited = failure_class in {
                            PROVIDER_RATE_LIMIT, PROVIDER_CONCURRENCY_LIMIT,
                        }
                        delay_snapshot = snapshot
                        if error_policy is not None and not error_policy.use_retry_after:
                            delay_snapshot = replace(snapshot, retry_after=None)
                        shared_cooldown = limited and bool(budgets) and quota_config.get("retry_scope") == "pool"
                        honor_delay = limited and (policy.enabled or shared_cooldown)
                        provider_delay = delay_snapshot.rate_limit_delay() if honor_delay else None
                        if honor_delay and provider_delay is None:
                            provider_delay = norm.retry_after
                        cooldown = self._mark_failure(
                            ep, norm, e, latency_ms=latency_ms, on_event=on_event,
                            attempt=attempt_no, provider_delay=provider_delay, error_policy=error_policy,
                        )
                        if shared_cooldown:
                            self._quota.block_budget(budget_key, provider_delay if provider_delay is not None else cooldown)
                        account_quota_exhausted = (
                            norm.code == QUOTA_EXCEEDED or failure_class == PROVIDER_QUOTA
                        )
                        if account_quota_exhausted:
                            provider_quota_attempts[account_scope] = provider_quota_attempts.get(account_scope, 0) + 1
                            if provider_quota_attempts[account_scope] >= max_quota_attempts_per_account:
                                reason = f"account quota exhausted ({norm.provider_code or norm.code})"
                                if quota_blocked_accounts.setdefault(account_scope, reason) == reason:
                                    record_event(
                                        "provider_account_quota_blocked",
                                        role=role,
                                        provider=ep.name,
                                        base_url=ep.base_url,
                                        model=ep.model,
                                        error_code=norm.code,
                                        provider_code=norm.provider_code,
                                        attempts=provider_quota_attempts[account_scope],
                                        selection_path=selection_path,
                                        scope="run",
                                    )
                                    self._emit_event(on_event, "account_quota_blocked", ep, attempt_no, reason)
                                    # Run-scoped only: skip other same-account models in this run.
                                    # The failed model keeps its own normal cooldown from _mark_failure.
                                    # Do NOT persist account-down state to other same-account models;
                                    # next run gets one detection attempt, then blocks for that run.
                        if not capacity_error and (status is not None or headers):
                            # Ollama still honors actual upstream Retry-After with quota routing enabled.
                            quota_delay = (provider_delay or 0.0) if ep.is_ollama and error_policy is None else cooldown
                            self._quota.observe(
                                quota_key, snapshot, start_perf, quota_delay if limited else 0.0,
                            )
                            self._persist_quota(ep, snapshot, quota_key)
                        if pool_slot is not None and not capacity_error:
                            node_delay = cooldown if norm.code == LOCAL_CONNECTION_FAILED else provider_delay
                            pool.record_failure(pool_slot, error=norm, provider_delay=node_delay)
                        if policy.enabled and limited and (
                            error_policy is None or error_policy.options.get("retryable") is not False
                        ):
                            wait_seconds = self._quota.hint(quota_key, policy).wait_seconds
                            retry_at[endpoint_key] = self._clock.monotonic() + wait_seconds
                            if pool_slot is not None:
                                with pool_slot.lock:
                                    retry_at[endpoint_key] = max(
                                        retry_at[endpoint_key], pool_slot.health.open_until,
                                    )
                        span.set_error(
                            error_type=type(e).__name__,
                            error_code=getattr(norm, "code", None),
                            http_status=norm.http_status if norm.http_status is not None else status,
                            outcome="failover",
                        )
                        span.record.meta.update(node_rpm_status())
                        span.record.meta["failure_class"] = failure_class
                        span.record.meta["retryable"] = norm.retryable
                        if error_policy is not None and ep.error_policy is not None:
                            span.record.meta["error_policy"] = ep.error_policy.template
                            span.record.meta["error_rule"] = error_policy.rule_id or "fallback"
                            resolution = ep.error_policy.resolution
                            if resolution is not None and len(resolution.sources) > 1:
                                rule_source = (
                                    resolution.rule_sources.get(error_policy.rule_id)
                                    if error_policy.rule_id is not None else resolution.fallback_sources.get("code")
                                )
                                span.record.meta["error_policy_origin"] = {
                                    "rule": rule_source,
                                    "cooldown": resolution.policy_sources.get(norm.code, {}).get("cooldown", "core:defaults"),
                                }
                        if text_misses:
                            span.record.meta["error_rule_text_misses"] = text_misses
                        if parser_paths:
                            span.record.meta["error_parser_paths"] = parser_paths
                        if capacity_error:
                            span.record.meta["provider_capacity"] = True
                        if norm.provider_code is not None:
                            span.record.meta["provider_code"] = norm.provider_code
                        if norm.retry_after is not None:
                            span.record.meta["retry_after"] = norm.retry_after
                        if norm.response_http_status is not None:
                            span.record.meta["response_http_status"] = norm.response_http_status
                        self._emit_event(on_event, "error", ep, attempt_no, str(e))
                        return None

            return None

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
            errors.append(f"{preferred.name}/{preferred.model}: does not meet requirements ({needs})")
            record_event(
                "role_selection_fallback",
                role=role,
                requested_provider=getattr(role_hint, "provider", None),
                requested_model=getattr(role_hint, "model", None),
                reason="needs_not_met",
            )
            preferred = None
        requested_model = role_hint.model if role_hint else None
        prefer_tags = role_hint.prefer_tags if role_hint else None
        max_pool_attempts = max(1, min(pool.config.max_attempts_per_request, 10)) if pool else 0

        def _node_endpoint(node: Node) -> ProviderEndpoint:
            return ProviderEndpoint(
                name=node.name,
                base_url=node.endpoint,
                model=requested_model or (node.models[0] if node.models else ""),
                api_key_env=node.api_key_env or "",
                api_key_optional=bool(getattr(node, "api_key_optional", False)),
                timeout=node.timeout,
                max_ctx=node.max_ctx,
                supports_tools=node.supports_tools,
                supports_json_mode=node.supports_json_mode,
                tier=node.tier,
                cost_in=node.cost_in,
                cost_out=node.cost_out,
                lan_allowlist=lan_allowlist,
                provider_type=node.provider_type,
            )

        def _node_rank(node: Node) -> tuple[bool, bool, float]:
            ep = _node_endpoint(node)
            priority = 1 / (1 + max(0, node.priority))
            return _rank(ep, priority) if quality_rank else self._quota_rank(ep, policy, priority)

        def _note_node_cooldown(node: Node, open_until: float) -> None:
            nonlocal blocked_before_request, missing_credentials
            ep = _node_endpoint(node)
            api_key = os.environ.get(ep.api_key_env, "") if ep.api_key_env else "ollama"
            if not api_key:
                if ep.api_key_env and bool(getattr(ep, "api_key_optional", False)):
                    api_key = ""
                else:
                    missing_credentials = True
                    return
            blocked_before_request = True
            if not policy.enabled:
                return
            key = self._quota_key(ep, api_key)
            self._restore_quota(key)
            hint = self._quota.hint(key, policy)
            if not hint.long_exhausted and hint.wait_seconds > 0:
                key = (ep.base_url.rstrip("/"), ep.model, api_key)
                retry_at[key] = max(
                    retry_at.get(key, 0.0), open_until, self._clock.monotonic() + hint.wait_seconds,
                )

        def _try_node(
            slot: NodeSlot, *, allow_reserve: bool = False, remaining_attempts: int = 1,
            deferred_model: str | None = None,
        ) -> ChatResponse | None:
            try:
                ep = _node_endpoint(slot.node)
                if deferred_model is not None:
                    ep = replace(ep, model=deferred_model)
                elif slot.node.model_switching_static and not requested_model:
                    started = attempt_no
                    for model in slot.node.models:
                        if not _is_likely_chat_model_name(model):
                            continue
                        result = _attempt(
                            replace(ep, model=model), "node", pool_slot=slot, allow_reserve=allow_reserve,
                        )
                        if result is not None:
                            return result
                        with slot.lock:
                            if slot.health.state != NodeState.CLOSED:
                                break
                        if attempt_no - started >= remaining_attempts:
                            break
                    return None
                return _attempt(ep, "node", pool_slot=slot, allow_reserve=allow_reserve)
            finally:
                pool.release(slot)

        def _route_once() -> ChatResponse | None:
            pool_attempts = {False: 0, True: 0}

            def try_pool(fallback: bool) -> ChatResponse | None:
                if pool is None:
                    return None
                excluded_nodes = excluded | {
                    name for name, slot in pool.slots.items() if slot.node.fallback != fallback
                }
                initially_excluded = len(excluded_nodes)
                while pool_attempts[fallback] < max_pool_attempts:
                    _check_cancelled()
                    slot = pool.acquire(
                        model=requested_model,
                        role=role,
                        prefer_tags=prefer_tags,
                        exclude=excluded_nodes,
                        needs=needs,
                        routing_rank=_node_rank if policy.enabled or quality_rank else None,
                        on_cooldown=_note_node_cooldown,
                    )
                    if slot is None:
                        break
                    excluded_nodes.add(slot.node.name)
                    previous_attempt = attempt_no
                    result = _try_node(
                        slot, remaining_attempts=max_pool_attempts - pool_attempts[fallback],
                    )
                    if result is not None:
                        return result
                    # A skipped Ollama node leaves room to try the next pool candidate.
                    attempts = attempt_no - previous_attempt
                    if not slot.node.model_switching_static:
                        attempts = int(attempts > 0)
                    pool_attempts[fallback] += max(attempts, int(not policy.enabled and not slot.node.is_ollama))
                if len(excluded_nodes) != initially_excluded and not fallback:
                    record_event("node_selection_fallback", role=role, reason="no_successful_node")
                return None

            primary = try_pool(fallback=False)
            if primary is not None:
                return primary

            if preferred is not None:
                result = _attempt(preferred, "role_specific")
                if result is not None:
                    return result
                record_event(
                    "role_selection_fallback",
                    role=role,
                    requested_provider=role_hint.provider,
                    requested_model=role_hint.model,
                    reason="role_specific_failed",
                )

            ordered = candidates
            use_help = bool(self.model_help_routing and self.model_help_db)
            if policy.enabled or (quality_rank and quality_rows) or use_help:
                ranked = sorted(
                    enumerate(candidates),
                    key=lambda item: (
                        _rank(item[1], 1 / (item[0] + 1)) if (quality_rank or use_help)
                        else self._quota_rank(item[1], policy, 1 / (item[0] + 1))
                    ),
                )
                ordered = [ep for _, ep in ranked]
            if quality_rank and quality_policy.prune:
                survivors = [ep for ep in ordered if not _quality(ep)[1]]
                if survivors:
                    ordered = survivors
            for ep in ordered:
                result = _attempt(ep, "chain")
                if result is not None:
                    return result

            fallback = try_pool(fallback=True)
            if fallback is not None:
                return fallback

            for ep, path, node_name in deferred:
                if node_name is None:
                    result = _attempt(ep, path, allow_reserve=True)
                else:
                    fallback_node = pool.slots[node_name].node.fallback
                    if pool_attempts[fallback_node] >= max_pool_attempts:
                        continue
                    slot = pool.acquire(
                        model=requested_model, role=role, needs=needs,
                        exclude=set(pool.slots) - {node_name},
                        on_cooldown=_note_node_cooldown,
                    )
                    if slot is None:
                        continue
                    previous_attempt = attempt_no
                    result = _try_node(
                        slot, allow_reserve=True,
                        deferred_model=ep.model if slot.node.model_switching_static else None,
                    )
                    pool_attempts[fallback_node] += int(attempt_no != previous_attempt)
                if result is not None:
                    return result
            return None

        wait_remaining = policy.max_wait_seconds if policy.enabled else 0.0
        for retry in range(policy.max_retries + 1 if policy.enabled else 1):
            result = _route_once()
            if result is not None:
                return result
            if not retry_at or retry == policy.max_retries or wait_remaining <= 0:
                break
            next_retry = min(retry_at.values())
            delay = max(0.0, next_retry - self._clock.monotonic())
            if delay > wait_remaining:
                break
            record_event("provider_rate_limit_wait", role=role, wait_seconds=delay, retry=retry + 1)
            if _cancel is not None:
                _cancel.wait(delay)
                _check_cancelled()
            else:
                self._clock.sleep(delay)
            wait_remaining -= delay
            now = self._clock.monotonic()
            ready_keys = [key for key, ready in retry_at.items() if ready <= now]
            failed_endpoints.difference_update(ready_keys)
            for key in ready_keys:
                del retry_at[key]
            deferred.clear()

        if blocked_before_request or errors:
            record_event("routing_stopped", role=role, reason="no_eligible_fallback")

        if attempt_no == 0 and blocked_before_request and not missing_credentials:
            raise ProvidersUnavailableError(
                f"No providers available for role '{role}' due to cooldown or rate limits."
                + ("\n  - " + "\n  - ".join(errors) if errors else "")
            )

        if not candidates and not errors:
            if not chain_meets_needs:
                raise RuntimeError(f"No model for role '{role}' meets the requirements: {needs}")
            raise RuntimeError(
                f"No model available for role '{role}' (excluded_providers={sorted(excluded)!r})"
            )

        err = RuntimeError(
            f"All models for role '{role}' failed:\n  - " + "\n  - ".join(errors)
        )
        err.validation_exhausted = any(
            "rejected the response" in str(e)
            for e in errors
        )  # type: ignore[attr-defined]
        err.router_errors = list(errors)  # type: ignore[attr-defined]
        if last_validation_provider:
            err.provider_used = last_validation_provider  # type: ignore[attr-defined]
        raise err
