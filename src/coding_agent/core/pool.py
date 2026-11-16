from __future__ import annotations

import random
import threading
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class NodeState(str, Enum):
    CLOSED = "closed"        # healthy
    OPEN = "open"            # cooling down / unavailable
    HALF_OPEN = "half_open"  # probe allowed


@dataclass
class Node:
    """Concrete provider/resource node (endpoint) usable by the pool."""

    name: str
    endpoint: str
    provider_type: str = "openai_compat"
    models: list[str] = field(default_factory=list)
    api_key_env: str | None = None
    max_concurrent: int = 4
    rpm_limit: int | None = None
    priority: int = 0  # smaller = preferred
    tags: set[str] = field(default_factory=set)
    timeout: int = 120

    def supports_model(self, model: str | None) -> bool:
        if not model:
            return True
        return model in self.models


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

    def __init__(self, nodes: list[Node] | None = None, config: PoolConfig | None = None):
        self.config = config or PoolConfig()
        self.slots: dict[str, NodeSlot] = {}
        self._lock = threading.Lock()
        for n in nodes or []:
            self.slots[n.name] = NodeSlot(node=n)

    def get_slot(self, name: str) -> NodeSlot | None:
        return self.slots.get(name)

    def _refresh_state(self, slot: NodeSlot, now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        h = slot.health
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
                    if slot.node.name in excluded:
                        continue
                    if not slot.node.supports_model(model):
                        continue
                    if h.state == NodeState.OPEN:
                        continue
                    if h.state == NodeState.HALF_OPEN and h.probe_in_flight:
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

            # Priority (asc), least-loaded (more free capacity first), latency (asc), name for stability
            candidates.sort(
                key=lambda s: (
                    int(s.node.priority),
                    -int(s.available_capacity),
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
                    if chosen.health.probe_in_flight:
                        return None
                    chosen.health.probe_in_flight = True
                chosen.active_count += 1
            return chosen

    def release(self, slot: NodeSlot | None) -> None:
        if slot is None:
            return
        with slot.lock:
            slot.active_count = max(0, int(slot.active_count) - 1)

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

    def _classify_error(self, error: Any) -> str:
        # NormalizedError-like objects or raw exceptions
        etype = str(getattr(error, "type", "") or "").lower()
        code = str(getattr(error, "code", "") or "").upper()
        status = getattr(error, "http_status", None)
        msg = str(getattr(error, "message", "") or str(error or "")).lower()

        if etype in {"auth", "authentication", "permission", "config", "invalid_request", "bad_request"}:
            return "permanent"
        if code in {"AUTHENTICATION_ERROR", "PERMISSION_DENIED", "INVALID_REQUEST", "NOT_FOUND"}:
            return "permanent"
        if status in {400, 401, 403, 404}:
            return "permanent"
        if status == 429 or "rate limit" in msg or code == "RATE_LIMIT_EXCEEDED" or etype == "rate_limit":
            return "rate_limit"
        return "transient"

    def record_failure(self, slot: NodeSlot, error: Any = None) -> None:
        with slot.lock:
            h = slot.health
            # If this was a half-open probe, clear probe flag before deciding next state
            was_probe = (h.state == NodeState.HALF_OPEN)
            h.probe_in_flight = False
            h.consecutive_failures += 1
            kind = self._classify_error(error)

            if kind == "permanent":
                # Config/auth/request errors: do not auto-cooldown as "retriable soon"
                h.state = NodeState.OPEN
                h.open_until = float("inf")
                h.cooldown_seconds = float("inf")
                return

            retry_after = getattr(error, "retry_after", None)
            if kind == "rate_limit":
                base = float(retry_after or 60.0)
            else:
                base = float(self.config.base_cooldown_seconds)

            threshold = max(1, int(self.config.failure_threshold))
            if h.consecutive_failures >= threshold or was_probe:
                level = max(0, h.consecutive_failures - threshold)
                cooldown = base * (2 ** level)
                if was_probe and h.cooldown_seconds and h.cooldown_seconds != float("inf"):
                    cooldown = max(cooldown, h.cooldown_seconds * 2)
                cooldown = min(cooldown, float(self.config.max_cooldown_seconds))
                cooldown *= random.uniform(0.8, 1.2)
                h.cooldown_seconds = max(1.0, cooldown)
                h.state = NodeState.OPEN
                h.open_until = time.monotonic() + h.cooldown_seconds
            else:
                # below threshold: keep closed/usable for now
                h.state = NodeState.CLOSED
                h.open_until = 0.0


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
                endpoint=endpoint,
                provider_type=str(cfg.get("provider_type") or "openai_compat"),
                models=[str(m) for m in models],
                api_key_env=(str(cfg.get("api_key_env")) if cfg.get("api_key_env") else None),
                max_concurrent=max(1, int(cfg.get("max_concurrent", 4))),
                rpm_limit=(int(cfg.get("rpm_limit")) if cfg.get("rpm_limit") is not None else None),
                priority=int(cfg.get("priority", 0)),
                tags=set(str(t) for t in tags if t is not None),
                timeout=int(cfg.get("timeout", 120)),
            )
        )
    return out
