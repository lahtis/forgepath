"""Optional SQLite-backed persistence for limited runtime state.

Opt-in only. Stores durable/non-secret state: provider/node cooldown-health and
cumulative usage totals. Never stores secrets, prompts, responses, or raw file
content.
"""

from __future__ import annotations

import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any


SCHEMA = """
CREATE TABLE IF NOT EXISTS provider_health (
  provider TEXT NOT NULL,
  model TEXT NOT NULL,
  failures INTEGER NOT NULL DEFAULT 0,
  open_until REAL NOT NULL DEFAULT 0,
  half_open INTEGER NOT NULL DEFAULT 0,
  last_error_code TEXT,
  cooldown_level INTEGER NOT NULL DEFAULT 0,
  latency_ema_ms REAL NOT NULL DEFAULT 0,
  updated_at REAL NOT NULL DEFAULT 0,
  PRIMARY KEY (provider, model)
);

CREATE TABLE IF NOT EXISTS node_health (
  name TEXT PRIMARY KEY,
  state TEXT NOT NULL DEFAULT 'closed',
  consecutive_failures INTEGER NOT NULL DEFAULT 0,
  open_until REAL NOT NULL DEFAULT 0,
  cooldown_seconds REAL NOT NULL DEFAULT 0,
  last_latency_ms REAL NOT NULL DEFAULT 0,
  updated_at REAL NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS usage_totals (
  key TEXT PRIMARY KEY,
  value REAL NOT NULL DEFAULT 0,
  updated_at REAL NOT NULL DEFAULT 0
);
"""


@dataclass
class ProviderHealthRow:
    provider: str
    model: str
    failures: int = 0
    open_until: float = 0.0
    half_open: bool = False
    last_error_code: str | None = None
    cooldown_level: int = 0
    latency_ema_ms: float = 0.0
    updated_at: float = 0.0


@dataclass
class NodeHealthRow:
    name: str
    state: str = "closed"
    consecutive_failures: int = 0
    open_until: float = 0.0
    cooldown_seconds: float = 0.0
    last_latency_ms: float = 0.0
    updated_at: float = 0.0


class StateDB:
    def __init__(self, path: str | Path):
        self.path = Path(path).expanduser()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.path), timeout=10)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        return conn

    def _init_db(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(SCHEMA)

    def close(self) -> None:
        # connections are per-operation; nothing persistent to close
        return None

    # --- provider health ---

    def load_provider_health(self) -> list[ProviderHealthRow]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT provider, model, failures, open_until, half_open, last_error_code, cooldown_level, latency_ema_ms, updated_at FROM provider_health"
            ).fetchall()
        out: list[ProviderHealthRow] = []
        for r in rows:
            out.append(
                ProviderHealthRow(
                    provider=str(r[0]),
                    model=str(r[1]),
                    failures=int(r[2] or 0),
                    open_until=float(r[3] or 0.0),
                    half_open=bool(r[4]),
                    last_error_code=(str(r[5]) if r[5] is not None else None),
                    cooldown_level=int(r[6] or 0),
                    latency_ema_ms=float(r[7] or 0.0),
                    updated_at=float(r[8] or 0.0),
                )
            )
        return out

    def save_provider_health(self, row: ProviderHealthRow) -> None:
        now = time.time()
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO provider_health(provider, model, failures, open_until, half_open, last_error_code, cooldown_level, latency_ema_ms, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(provider, model) DO UPDATE SET
                  failures=excluded.failures,
                  open_until=excluded.open_until,
                  half_open=excluded.half_open,
                  last_error_code=excluded.last_error_code,
                  cooldown_level=excluded.cooldown_level,
                  latency_ema_ms=excluded.latency_ema_ms,
                  updated_at=excluded.updated_at
                """,
                (
                    row.provider,
                    row.model,
                    int(row.failures),
                    float(row.open_until),
                    1 if row.half_open else 0,
                    row.last_error_code,
                    int(row.cooldown_level),
                    float(row.latency_ema_ms),
                    float(row.updated_at or now),
                ),
            )

    # --- node health ---

    def load_node_health(self) -> list[NodeHealthRow]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT name, state, consecutive_failures, open_until, cooldown_seconds, last_latency_ms, updated_at FROM node_health"
            ).fetchall()
        out: list[NodeHealthRow] = []
        for r in rows:
            out.append(
                NodeHealthRow(
                    name=str(r[0]),
                    state=str(r[1] or "closed"),
                    consecutive_failures=int(r[2] or 0),
                    open_until=float(r[3] or 0.0),
                    cooldown_seconds=float(r[4] or 0.0),
                    last_latency_ms=float(r[5] or 0.0),
                    updated_at=float(r[6] or 0.0),
                )
            )
        return out

    def save_node_health(self, row: NodeHealthRow) -> None:
        now = time.time()
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO node_health(name, state, consecutive_failures, open_until, cooldown_seconds, last_latency_ms, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(name) DO UPDATE SET
                  state=excluded.state,
                  consecutive_failures=excluded.consecutive_failures,
                  open_until=excluded.open_until,
                  cooldown_seconds=excluded.cooldown_seconds,
                  last_latency_ms=excluded.last_latency_ms,
                  updated_at=excluded.updated_at
                """,
                (
                    row.name,
                    str(row.state),
                    int(row.consecutive_failures),
                    float(row.open_until),
                    float(row.cooldown_seconds),
                    float(row.last_latency_ms),
                    float(row.updated_at or now),
                ),
            )

    # --- usage totals ---

    def increment_usage(self, key: str, delta: float = 1.0) -> float:
        now = time.time()
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO usage_totals(key, value, updated_at) VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value = value + excluded.value, updated_at=excluded.updated_at
                """,
                (str(key), float(delta), now),
            )
            row = conn.execute("SELECT value FROM usage_totals WHERE key = ?", (str(key),)).fetchone()
        return float(row[0] if row else 0.0)

    def get_usage(self, key: str) -> float:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT value FROM usage_totals WHERE key = ?", (str(key),)).fetchone()
        return float(row[0] if row else 0.0)

    def get_all_usage(self) -> dict[str, float]:
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT key, value FROM usage_totals").fetchall()
        return {str(k): float(v) for k, v in rows}
