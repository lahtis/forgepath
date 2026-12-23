from __future__ import annotations

import random
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum
from ipaddress import ip_address, ip_network
from typing import Any
from urllib.parse import urlsplit

from .errors.classify import (
    PROVIDER_CONCURRENCY_LIMIT,
    PROVIDER_RATE_LIMIT,
    PROVIDER_TRANSIENT,
    classify_provider_error,
)
from .errors.providers import is_ollama_endpoint


class NodeState(StrEnum):
    CLOSED = "closed"        # healthy
    OPEN = "open"            # cooling down / unavailable
    HALF_OPEN = "half_open"  # probe allowed


_LOCAL_NODE_NETWORKS = tuple(map(ip_network, (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16", "fc00::/7", "fe80::/10",
)))


TIER_PRIORITY = {"local": 0, "free": 1, "paid": 2}


@dataclass
class Node:
    """Concrete provider/resource node (endpoint) usable by the pool."""

    name: str
    endpoint: str
    provider_type: str = "openai_compat"
    models: list[str] = field(default_factory=list)
    api_key_env: str | None = None
    api_key_optional: bool = False
    max_concurrent: int = 4
    rpm_limit: int | None = None
    priority: int = 0  # smaller = preferred
    tags: set[str] = field(default_factory=set)
    role: str = ""
    fallback: bool = False
    timeout: int = 120
    max_ctx: int = 4096
    supports_tools: bool = False
    supports_json_mode: bool | None = None
    tier: str = "paid"  # local | free | paid
    cost_in: float = 0.0
    cost_out: float = 0.0
    gtk4_model_context_windows: dict[str, int] = field(default_factory=dict)
    model_response_tokens: dict[str, dict[str, int]] = field(default_factory=dict)
    model_switching_static: bool = False

    @property
    def is_ollama(self) -> bool:
        return is_ollama_endpoint(self.name, self.endpoint, provider_type=self.provider_type)

    def display_tags(self) -> list[str]:
        tags = set(self.tags) - {"slow", "fast"}
        host = ""
        try:
            host = urlsplit(self.endpoint).hostname or ""
            address = ip_address(host)
            local = address.is_loopback or any(address in network for network in _LOCAL_NODE_NETWORKS)
        except ValueError:
            local = host == "localhost"
        if self.tier == "local" or local:
            tags.add("local")
        if self.rpm_limit is not None and self.rpm_limit > 0:
            tags.add("slow" if self.rpm_limit < 5 else "fast")
        return sorted(tags)

    def supports_model(self, model: str | None) -> bool:
        if not model:
            return True
        return model in self.models

    def supports_needs(self, needs: Any | None) -> bool:
        if needs is None:
            return True
        max_ctx = int(getattr(needs, "max_ctx", 0) or 0)
        if self.max_ctx < max_ctx:
            return False
        if bool(getattr(needs, "tools", False)) and not self.supports_tools:
            return False
        if bool(getattr(needs, "json_output", False)) and self.supports_json_mode is False:
            return False
        return True


@dataclass
class PoolConfig:
    max_attempts_per_request: int = 3
    base_cooldown_seconds: float = 900.0
    max_cooldown_seconds: float = 3600.0
    failure_threshold: int = 2


@dataclass
class NodeHealth:
    state: NodeState = NodeState.CLOSED
    consecutive_failures: int = 0
    open_until: float = 0.0
    cooldown_seconds: float = 0.0
    last_latency_ms: float = 0.0
    probe_in_flight: bool = False


@dataclass
class NodeSlot:
    node: Node
    health: NodeHealth = field(default_factory=NodeHealth)
    lock: threading.Lock = field(default_factory=threading.Lock)
    active_count: int = 0

    @property
    def available_capacity(self) -> int:
        return max(0, int(self.node.max_concurrent) - int(self.active_count))


class NodePool:
    """Synchronous node pool for provider selection, health/cooldown, and load hints.

    Backward-compatible integration point: router can use this when configured,
    otherwise existing chain-based behavior remains unchanged.
    """

    def __init__(self, nodes: list[Node] | None = None, config: PoolConfig | None = None, state_db: Any | None = None):
        self.config = config or PoolConfig()
        self.slots: dict[str, NodeSlot] = {}
        self._lock = threading.Lock()
        self.state_db = state_db
        for n in nodes or []:
            self.slots[n.name] = NodeSlot(node=n)
        self._load_persisted_health()

    def _load_persisted_health(self) -> None:
        db = getattr(self, "state_db", None)
        if db is None:
            return
        try:
            rows = db.load_node_health()
        except Exception:
            return
        now_mono = time.monotonic()
        now_wall = time.time()
        for row in rows:
            slot = self.slots.get(str(row.name))
            if slot is None:
                continue
            open_until = 0.0
            if str(row.state) == "open":
                if float(row.open_until or 0.0) == float("inf") or row.open_until is None:
                    open_until = float("inf")
                elif float(row.open_until or 0.0) > now_wall:
                    open_until = now_mono + max(0.0, float(row.open_until) - now_wall)
                else:
                    open_until = 0.0
            h = slot.health
            h.consecutive_failures = int(row.consecutive_failures or 0)
            h.cooldown_seconds = float(row.cooldown_seconds or 0.0)
            h.last_latency_ms = float(row.last_latency_ms or 0.0)
            h.probe_in_flight = False
            if open_until == float("inf"):
                h.state = NodeState.OPEN
                h.open_until = float("inf")
            elif open_until > 0:
                h.state = NodeState.OPEN
                h.open_until = open_until
            else:
                # expired cooldown -> half-open/closed depending on failures
                h.state = NodeState.HALF_OPEN if h.consecutive_failures > 0 else NodeState.CLOSED
                h.open_until = 0.0

    def _persist_node_health(self, slot: NodeSlot) -> None:
        db = getattr(self, "state_db", None)
        if db is None:
            return
        try:
            from .state_db import NodeHealthRow

            h = slot.health
            now_mono = time.monotonic()
            now_wall = time.time()
            open_until_wall = 0.0
            if h.state == NodeState.OPEN:
                if h.open_until == float("inf"):
                    open_until_wall = float("inf")
                elif h.open_until > now_mono:
                    open_until_wall = now_wall + max(0.0, h.open_until - now_mono)
            row = NodeHealthRow(
                name=slot.node.name,
                state=h.state.value if isinstance(h.state, NodeState) else str(h.state),
                consecutive_failures=int(h.consecutive_failures),
                open_until=float(open_until_wall),
                cooldown_seconds=float(h.cooldown_seconds),
                last_latency_ms=float(h.last_latency_ms),
                updated_at=now_wall,
            )
            db.save_node_health(row)
        except Exception:
            return

    def get_slot(self, name: str) -> NodeSlot | None:
        return self.slots.get(name)

    def _refresh_state(self, slot: NodeSlot, now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        h = slot.health
        if slot.node.is_ollama:
            h.state = NodeState.CLOSED
            h.open_until = 0.0
            h.cooldown_seconds = 0.0
            h.probe_in_flight = False
            return
        if h.state == NodeState.OPEN and h.open_until != float("inf") and now >= h.open_until:
            h.state = NodeState.HALF_OPEN
            h.open_until = 0.0
            h.probe_in_flight = False

    def acquire(
        self,
        *,
        model: str | None = None,
        role: str | None = None,
        prefer_tags: set[str] | frozenset[str] | list[str] | tuple[str, ...] | None = None,
        exclude: set[str] | frozenset[str] | list[str] | tuple[str, ...] | None = None,
        needs: Any | None = None,
        routing_rank: Callable[[Node], tuple] | None = None,
        on_cooldown: Callable[[Node, float], None] | None = None,
    ) -> NodeSlot | None:
        """Select best eligible node, or None if no node is currently usable."""
        pref = set(prefer_tags or [])
        excluded = set(exclude or [])
        now = time.monotonic()

        with self._lock:
            candidates: list[NodeSlot] = []
            for slot in self.slots.values():
                with slot.lock:
                    self._refresh_state(slot, now)
                    h = slot.health
                    if slot.node.name in excluded or (slot.node.role and slot.node.role != role):
                        continue
                    if not slot.node.supports_model(model):
                        continue
                    if not slot.node.supports_needs(needs):
                        continue
                    if h.state == NodeState.OPEN:
                        if on_cooldown is not None:
                            on_cooldown(slot.node, h.open_until)
                        continue
                    if h.state == NodeState.HALF_OPEN and (h.probe_in_flight or slot.active_count):
                        continue
                    if slot.available_capacity <= 0:
                        continue
                    candidates.append(slot)

            if not candidates:
                return None

            # Tag preference
            if pref:
                tagged = [s for s in candidates if (set(s.node.tags) & pref)]
                if tagged:
                    candidates = tagged

            # Priority (asc), tier/cost/latency aware, least-loaded, stable name
            candidates.sort(
                key=lambda s: (
                    *(routing_rank(s.node) if routing_rank is not None else ()),
                    int(s.node.priority),
                    TIER_PRIORITY.get(str(s.node.tier), 9),
                    -int(s.available_capacity),
                    float(s.node.cost_in + s.node.cost_out),
                    float(s.health.last_latency_ms or 0.0),
                    s.node.name,
                )
            )

            chosen = candidates[0]
            with chosen.lock:
                # Re-check under slot lock in case of races
                self._refresh_state(chosen, now)
                if chosen.health.state == NodeState.OPEN or chosen.available_capacity <= 0:
                    return None
                if chosen.health.state == NodeState.HALF_OPEN:
                    if chosen.health.probe_in_flight or chosen.active_count:
                        return None
                    chosen.health.probe_in_flight = True
                chosen.active_count += 1
            return chosen

    def release(self, slot: NodeSlot | None) -> None:
        if slot is None:
            return
        with slot.lock:
            slot.active_count = max(0, int(slot.active_count) - 1)
            if slot.active_count == 0 and slot.health.state == NodeState.HALF_OPEN:
                slot.health.probe_in_flight = False

    def record_success(self, slot: NodeSlot, latency_ms: float | None = None) -> None:
        with slot.lock:
            h = slot.health
            h.consecutive_failures = 0
            h.state = NodeState.CLOSED
            h.cooldown_seconds = 0.0
            h.open_until = 0.0
            h.probe_in_flight = False
            if latency_ms is not None:
                try:
                    val = float(latency_ms)
                except Exception:
                    val = 0.0
                if h.last_latency_ms <= 0:
                    h.last_latency_ms = val
                else:
                    h.last_latency_ms = (0.7 * h.last_latency_ms) + (0.3 * val)
        self._persist_node_health(slot)

    def record_failure(
        self, slot: NodeSlot, error: Any = None, *, provider_delay: float | None = None,
    ) -> None:
        if slot.node.is_ollama:
            return
        kind = classify_provider_error(error)
        with slot.lock:
            h = slot.health
            h.probe_in_flight = False
            if kind not in {PROVIDER_TRANSIENT, PROVIDER_RATE_LIMIT, PROVIDER_CONCURRENCY_LIMIT}:
                # The result does not establish the health of the node.
                return
            was_probe = h.state == NodeState.HALF_OPEN
            h.consecutive_failures += 1
            base = float(self.config.base_cooldown_seconds)
            if kind == PROVIDER_RATE_LIMIT:
                base = max(30.0, min(base, 300.0))
            elif kind == PROVIDER_CONCURRENCY_LIMIT:
                base = min(5.0, base)

            threshold = max(1, int(self.config.failure_threshold))
            if h.consecutive_failures >= threshold or was_probe:
                level = max(0, h.consecutive_failures - threshold)
                cooldown = base * (2 ** level)
                if was_probe and h.cooldown_seconds and h.cooldown_seconds != float("inf"):
                    cooldown = max(cooldown, h.cooldown_seconds * 2)
                retry_after = getattr(error, "retry_after", None) or 0.0
                cooldown = max(cooldown * random.uniform(0.8, 1.2), retry_after)
                cooldown = min(cooldown, float(self.config.max_cooldown_seconds))
                h.cooldown_seconds = max(1.0, cooldown)
                if provider_delay is not None:
                    h.cooldown_seconds = max(0.05, provider_delay)
                h.state = NodeState.OPEN
                h.open_until = time.monotonic() + h.cooldown_seconds
            else:
                # below threshold: keep closed/usable for now
                h.state = NodeState.CLOSED
                h.open_until = 0.0
        self._persist_node_health(slot)


def pool_config_from_dict(data: dict[str, Any] | None) -> PoolConfig:
    d = data or {}
    return PoolConfig(
        max_attempts_per_request=max(1, int(d.get("max_attempts_per_request", 3))),
        base_cooldown_seconds=float(d.get("base_cooldown_seconds", 900.0)),
        max_cooldown_seconds=float(d.get("max_cooldown_seconds", 3600.0)),
        failure_threshold=max(1, int(d.get("failure_threshold", 2))),
    )


def nodes_from_config(data: dict[str, Any] | None) -> list[Node]:
    nodes_raw = data or {}
    out: list[Node] = []
    for name, cfg in nodes_raw.items():
        if not isinstance(cfg, dict):
            continue
        endpoint = str(cfg.get("endpoint") or cfg.get("base_url") or "")
        models = cfg.get("models") or []
        if isinstance(models, str):
            models = [models]
        if not endpoint or not isinstance(models, list):
            continue
        tags = cfg.get("tags") or []
        if isinstance(tags, str):
            tags = [tags]
        out.append(
            Node(
                name=str(name),
                role=str(cfg.get("role") or ""),
                fallback=bool(cfg.get("fallback", False)),
                endpoint=endpoint,
                provider_type=str(cfg.get("provider_type") or "openai_compat"),
                models=[str(m) for m in models],
                model_switching_static=bool(cfg.get("model_switching_static", False)),
                api_key_env=(str(cfg.get("api_key_env")) if cfg.get("api_key_env") else None),
                api_key_optional=bool(cfg.get("api_key_optional", False)),
                max_concurrent=max(1, int(cfg.get("max_concurrent", 4))),
                rpm_limit=(int(cfg.get("rpm_limit")) if cfg.get("rpm_limit") is not None else None),
                priority=int(cfg.get("priority", 0)),
                tags=set(str(t) for t in tags if t is not None),
                timeout=int(cfg.get("timeout", 120)),
                max_ctx=max(1, int(cfg.get("max_ctx", 4096))),
                supports_tools=bool(cfg.get("supports_tools", False)),
                supports_json_mode=(bool(cfg["supports_json_mode"]) if "supports_json_mode" in cfg else None),
                tier=str(cfg.get("tier", "paid") or "paid"),
                cost_in=max(0.0, float(cfg.get("cost_in", 0.0))),
                cost_out=max(0.0, float(cfg.get("cost_out", 0.0))),
                gtk4_model_context_windows=cfg.get("gtk4_model_context_windows", {}),
                model_response_tokens=cfg.get("model_response_tokens", {}),
            )
        )
    return out
