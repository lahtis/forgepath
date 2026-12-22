"""Optional SQLite-backed persistence for limited runtime state.

Stores provider/node health, usage totals, normalized quotas and evaluated model quality.
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from collections.abc import Iterable
from contextlib import closing
from dataclasses import astuple, dataclass
from pathlib import Path

from .api_budgets import SCHEMA as API_BUDGET_SCHEMA
from .api_budgets import ApiBudgetLedger
from .model_quality import QUALITY_QUERY, RECENT_DAYS, ModelQuality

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

CREATE TABLE IF NOT EXISTS model_stats (
  provider TEXT NOT NULL,
  model TEXT NOT NULL,
  calls INTEGER NOT NULL DEFAULT 0,
  successes INTEGER NOT NULL DEFAULT 0,
  errors INTEGER NOT NULL DEFAULT 0,
  total_latency_ms REAL NOT NULL DEFAULT 0,
  latency_count INTEGER NOT NULL DEFAULT 0,
  last_error_code TEXT,
  last_failure_class TEXT,
  failure_class_counts TEXT NOT NULL DEFAULT '{}',
  model_digest TEXT NOT NULL DEFAULT '',
  response_model TEXT NOT NULL DEFAULT '',
  system_fingerprint TEXT NOT NULL DEFAULT '',
  deployment_id TEXT NOT NULL DEFAULT '',
  api_version TEXT NOT NULL DEFAULT '',
  identity_updated_at REAL NOT NULL DEFAULT 0,
  updated_at REAL NOT NULL DEFAULT 0,
  PRIMARY KEY (provider, model)
);

CREATE TABLE IF NOT EXISTS model_stats_task_class (
  provider TEXT NOT NULL,
  model TEXT NOT NULL,
  task_class TEXT NOT NULL,
  calls INTEGER NOT NULL DEFAULT 0,
  successes INTEGER NOT NULL DEFAULT 0,
  errors INTEGER NOT NULL DEFAULT 0,
  total_latency_ms REAL NOT NULL DEFAULT 0,
  latency_count INTEGER NOT NULL DEFAULT 0,
  last_error_code TEXT,
  last_failure_class TEXT,
  failure_class_counts TEXT NOT NULL DEFAULT '{}',
  model_digest TEXT NOT NULL DEFAULT '',
  response_model TEXT NOT NULL DEFAULT '',
  system_fingerprint TEXT NOT NULL DEFAULT '',
  deployment_id TEXT NOT NULL DEFAULT '',
  api_version TEXT NOT NULL DEFAULT '',
  identity_updated_at REAL NOT NULL DEFAULT 0,
  updated_at REAL NOT NULL DEFAULT 0,
  PRIMARY KEY (provider, model, task_class)
);

CREATE TABLE IF NOT EXISTS model_quality (
  id INTEGER PRIMARY KEY,
  run_id TEXT NOT NULL,
  provider TEXT NOT NULL,
  model TEXT NOT NULL,
  source TEXT NOT NULL CHECK (source IN ('benchmark', 'live')),
  task_class TEXT NOT NULL,
  mode TEXT NOT NULL CHECK (mode IN ('edit', 'diff')),
  prompt_version INTEGER NOT NULL DEFAULT 0,
  model_identity TEXT NOT NULL DEFAULT '',
  passed INTEGER NOT NULL CHECK (passed IN (0, 1)),
  retries INTEGER NOT NULL CHECK (retries >= 0),
  duration_ms REAL NOT NULL CHECK (duration_ms >= 0),
  evaluated_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS model_quality_recent ON model_quality(task_class, mode, prompt_version, evaluated_at);

CREATE TABLE IF NOT EXISTS quota_cooldowns (
    scope TEXT PRIMARY KEY,
    expires REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS quota_reservations (
    id TEXT NOT NULL,
    scope TEXT NOT NULL,
    kind TEXT NOT NULL,
    period INTEGER NOT NULL,
    amount INTEGER NOT NULL,
    expires REAL NOT NULL,
    uncertain INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (id, scope, kind, period)
);
CREATE INDEX IF NOT EXISTS quota_reservations_scope
    ON quota_reservations (scope, kind, period, expires);
CREATE INDEX IF NOT EXISTS quota_reservations_expiry
    ON quota_reservations (expires);

CREATE TABLE IF NOT EXISTS quota_limits (
  provider TEXT NOT NULL,
  model TEXT NOT NULL,
  scope TEXT NOT NULL,
  scope_id TEXT NOT NULL,
  dimension TEXT NOT NULL,
  period_seconds INTEGER CHECK(period_seconds > 0),
  quota_limit INTEGER CHECK(quota_limit >= 0),
  remaining INTEGER CHECK(remaining >= 0),
  reset_at REAL,
  source TEXT NOT NULL,
  observed_at REAL,
  updated_at REAL NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS quota_limits_identity ON quota_limits (
  provider, model, scope, scope_id, dimension, COALESCE(period_seconds, 0), source
);
"""

_QUOTA_COLUMNS = (
    "provider, model, scope, scope_id, dimension, period_seconds, quota_limit, "
    "remaining, reset_at, source, observed_at, updated_at"
)


@dataclass(frozen=True)
class QuotaLimitRow:
    provider: str
    model: str
    scope: str
    scope_id: str
    dimension: str
    period_seconds: int | None
    limit: int | None
    remaining: int | None
    reset_at: float | None
    source: str
    observed_at: float | None
    updated_at: float = 0.0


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


@dataclass
class ModelStatsRow:
    provider: str
    model: str
    calls: int = 0
    successes: int = 0
    errors: int = 0
    total_latency_ms: float = 0.0
    latency_count: int = 0
    last_error_code: str | None = None
    last_failure_class: str | None = None
    failure_class_counts: dict[str, int] | None = None
    updated_at: float = 0.0


@dataclass
class ModelTaskStatsRow:
    provider: str
    model: str
    task_class: str
    calls: int = 0
    successes: int = 0
    errors: int = 0
    total_latency_ms: float = 0.0
    latency_count: int = 0
    last_error_code: str | None = None
    last_failure_class: str | None = None
    failure_class_counts: dict[str, int] | None = None
    updated_at: float = 0.0


class StateDB:
    def __init__(self, path: str | Path):
        self.path = Path(path).expanduser()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init_db()
        self.api_budgets = ApiBudgetLedger(self._connect)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.path), timeout=10)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        return conn

    def _init_db(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(SCHEMA + API_BUDGET_SCHEMA)
            cols = {row[1] for row in conn.execute("PRAGMA table_info(model_quality)").fetchall()}
            if "prompt_version" not in cols:
                conn.execute("ALTER TABLE model_quality ADD COLUMN prompt_version INTEGER NOT NULL DEFAULT 0")
            if "model_identity" not in cols:
                conn.execute("ALTER TABLE model_quality ADD COLUMN model_identity TEXT NOT NULL DEFAULT ''")
            conn.execute(
                "CREATE INDEX IF NOT EXISTS model_quality_recent ON model_quality(task_class, mode, prompt_version, evaluated_at)"
            )
            for table in ("model_stats", "model_stats_task_class"):
                tcols = {row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
                for col, ddl in (
                    ("model_digest", "ALTER TABLE {t} ADD COLUMN model_digest TEXT NOT NULL DEFAULT ''"),
                    ("response_model", "ALTER TABLE {t} ADD COLUMN response_model TEXT NOT NULL DEFAULT ''"),
                    ("system_fingerprint", "ALTER TABLE {t} ADD COLUMN system_fingerprint TEXT NOT NULL DEFAULT ''"),
                    ("deployment_id", "ALTER TABLE {t} ADD COLUMN deployment_id TEXT NOT NULL DEFAULT ''"),
                    ("api_version", "ALTER TABLE {t} ADD COLUMN api_version TEXT NOT NULL DEFAULT ''"),
                    ("identity_updated_at", "ALTER TABLE {t} ADD COLUMN identity_updated_at REAL NOT NULL DEFAULT 0"),
                ):
                    if col not in tcols:
                        conn.execute(ddl.format(t=table))

    def close(self) -> None:
        # connections are per-operation; nothing persistent to close
        return None

    def record_model_quality(
        self, *, run_id: str, provider: str, model: str, source: str, task_class: str,
        mode: str, passed: bool, retries: int, duration_ms: float, prompt_version: int | None = None,
        model_identity: str = "",
    ) -> None:
        if prompt_version is None:
            from .prompts import PROMPT_VERSION

            prompt_version = PROMPT_VERSION
        with self._lock, closing(self._connect()) as conn, conn:
            conn.execute(
                """INSERT INTO model_quality
                    (run_id, provider, model, source, task_class, mode, prompt_version, model_identity, passed, retries, duration_ms, evaluated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (run_id, provider, model, source, task_class, mode, int(prompt_version), str(model_identity or ""), passed, retries, duration_ms, time.time()),
            )

    def load_model_quality(self, task_class: str, mode: str, prompt_version: int | None = None) -> list[ModelQuality]:
        if prompt_version is None:
            from .prompts import PROMPT_VERSION

            prompt_version = PROMPT_VERSION
        now = time.time()
        with closing(self._connect()) as conn:
            rows = conn.execute(QUALITY_QUERY, {
                "task_class": task_class, "mode": mode, "prompt_version": int(prompt_version),
                "now": now, "since": now - RECENT_DAYS * 86400,
            }).fetchall()
        # rows: provider, model, source, model_identity, count, wp, wf, avg_retries, avg_duration, last_observed
        latest: dict[tuple[str, str, str], tuple[str, ModelQuality]] = {}
        for row in rows:
            provider, model, source, model_identity = row[0], row[1], row[2], str(row[3] or "")
            stats = ModelQuality(provider, model, source, int(row[4]), float(row[5] or 0), float(row[6] or 0), float(row[7] or 0), float(row[8] or 0))
            key = (provider, model, source)
            prev = latest.get(key)
            # rows are ordered by last_observed DESC per group; keep first (latest identity)
            if prev is None:
                latest[key] = (model_identity, stats)
            else:
                prev_identity, _ = prev
                # prefer non-empty identity over legacy empty when both exist? keep latest observed
                # already ordered desc, so first wins
                continue
        return [stats for _, stats in latest.values()]

    def block_quota_budget(self, key: tuple[str, str, str], delay: float) -> None:
        with closing(self._connect()) as conn, conn:
            conn.execute(
                """INSERT INTO quota_cooldowns (scope, expires) VALUES (?, ?)
                   ON CONFLICT(scope) DO UPDATE SET expires = max(expires, excluded.expires)""",
                (json.dumps(key), time.time() + delay),
            )

    def request_window_expirations(self, key: tuple[str, str, str], period: int, now: float) -> list[float]:
        with closing(self._connect()) as conn:
            return [row[0] for row in conn.execute(
                "SELECT expires FROM quota_reservations "
                "WHERE scope = ? AND kind = 'request' AND period = ? AND expires > ? ORDER BY expires",
                (json.dumps(key), period, now),
            )]

    def reserve_quota(self, windows, budgets, amount):
        """Check and reserve every window in one cross-process transaction."""
        from uuid import uuid4

        if not windows and not budgets:
            return 0.0, "", None
        with closing(self._connect()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            now = time.time()
            conn.execute("DELETE FROM quota_reservations WHERE expires <= ?", (now,))
            specs = {
                (json.dumps(key), "request", period): (limit, 1, now + period)
                for key, period, limit in sorted(windows, key=lambda window: -window[2])
            }
            specs.update({
                (json.dumps(key), "token", period): (limit, amount, expires)
                for key, period, limit, expires in budgets
            })
            conn.execute("DELETE FROM quota_cooldowns WHERE expires <= ?", (now,))
            wait, reason = 0.0, ""
            for scope in {json.dumps(key) for key, *_ in budgets}:
                row = conn.execute("SELECT expires FROM quota_cooldowns WHERE scope = ?", (scope,)).fetchone()
                if row and row[0] - now > wait:
                    wait, reason = row[0] - now, "shared_quota_cooldown"
            for (scope, kind, period), (limit, needed, _) in specs.items():
                rows = conn.execute(
                    "SELECT amount, expires FROM quota_reservations "
                    "WHERE scope = ? AND kind = ? AND period = ? ORDER BY expires",
                    (scope, kind, period),
                ).fetchall()
                deficit = sum(value for value, _ in rows) + needed - limit
                if deficit <= 0:
                    continue
                ready = float("inf")
                if needed <= limit:
                    for value, expires in rows:
                        deficit -= value
                        if deficit <= 0:
                            ready = expires - now
                            break
                if ready > wait:
                    wait = ready
                    reason = "request_quota" if kind == "request" else "weighted_token_budget"
            if wait:
                return wait, reason, None
            reservation = uuid4().hex
            conn.executemany(
                "INSERT INTO quota_reservations VALUES (?, ?, ?, ?, ?, ?, ?)",
                [(reservation, scope, kind, period, needed, expires, int(kind == "token"))
                 for (scope, kind, period), (_, needed, expires) in specs.items()],
            )
            return 0.0, "", reservation

    def settle_quota(self, reservation: str, *, actual: int | None, unsent: bool, rejected: bool) -> None:
        if not (unsent or rejected or actual is not None):
            return
        with closing(self._connect()) as conn, conn:
            if unsent:
                conn.execute("DELETE FROM quota_reservations WHERE id = ?", (reservation,))
            elif rejected:
                conn.execute("DELETE FROM quota_reservations WHERE id = ? AND kind = 'token'", (reservation,))
            else:
                conn.execute(
                    "UPDATE quota_reservations SET amount = ?, uncertain = 0 WHERE id = ? AND kind = 'token'",
                    (actual, reservation),
                )

    def save_quota_limits(self, rows: Iterable[QuotaLimitRow]) -> int:
        """Upsert the latest value per scope, window and source in one transaction."""
        now = time.time()
        values = [(*astuple(row)[:-1], now) for row in rows]
        if not values:
            return 0
        with self._lock, closing(self._connect()) as conn, conn:
            conn.executemany(
                f"""
                INSERT INTO quota_limits({_QUOTA_COLUMNS})
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(
                    provider, model, scope, scope_id, dimension, COALESCE(period_seconds, 0), source
                ) DO UPDATE SET
                  quota_limit=excluded.quota_limit,
                  remaining=excluded.remaining,
                  reset_at=excluded.reset_at,
                  observed_at=excluded.observed_at,
                  updated_at=excluded.updated_at
                WHERE quota_limits.observed_at IS NULL
                  OR excluded.observed_at >= quota_limits.observed_at
                """,
                values,
            )
            return conn.total_changes

    def load_quota_limits(
        self, *, provider: str | None = None, model: str | None = None,
    ) -> list[QuotaLimitRow]:
        with self._lock, closing(self._connect()) as conn:
            rows = conn.execute(
                f"""
                SELECT {_QUOTA_COLUMNS} FROM quota_limits
                WHERE (? IS NULL OR provider = ?) AND (? IS NULL OR model = ?)
                ORDER BY provider, model, scope, scope_id, dimension, period_seconds, source
                """,
                (provider, provider, model, model),
            ).fetchall()
        return [QuotaLimitRow(*row) for row in rows]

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

    # --- model quality stats (opt-in aggregates, no prompts/content) ---

    def record_model_stat(
        self,
        *,
        provider: str,
        model: str,
        success: bool,
        latency_ms: float | None = None,
        error_code: str | None = None,
        failure_class: str | None = None,
        task_class: str | None = None,
        model_digest: str | None = None,
        response_model: str | None = None,
        system_fingerprint: str | None = None,
        deployment_id: str | None = None,
        api_version: str | None = None,
    ) -> None:
        now = time.time()
        prov = str(provider or "")
        mdl = str(model or "")
        lat = max(0.0, float(latency_ms)) if latency_ms is not None else None
        tc = str(task_class or os.environ.get("FORGEPATH_TASK_CLASS", "") or "").strip().lower()
        if len(tc) > 64:
            tc = tc[:64]
        task_class = tc or None
        digest = str(model_digest or "")
        resp_model = str(response_model or "")
        fingerprint = str(system_fingerprint or "")
        dep_id = str(deployment_id or "")
        api_ver = str(api_version or "")
        identity = digest or fingerprint or resp_model

        def _reset_if_identity_changed(row: tuple | None, digest_idx: int, resp_idx: int, fp_idx: int) -> tuple | None:
            if not row or not identity:
                return row
            old_digest = str(row[digest_idx] or "")
            old_resp = str(row[resp_idx] or "")
            old_fp = str(row[fp_idx] or "")
            old_identity = old_digest or old_fp or old_resp
            if old_identity and old_identity != identity:
                return None
            return row

        with self._lock, closing(self._connect()) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                """
                SELECT calls, successes, errors, total_latency_ms, latency_count, last_error_code, last_failure_class, failure_class_counts,
                       model_digest, response_model, system_fingerprint, deployment_id, api_version, identity_updated_at
                FROM model_stats WHERE provider=? AND model=?
                """,
                (prov, mdl),
            ).fetchone()
            row = _reset_if_identity_changed(row, 8, 9, 10)
            if row:
                calls = int(row[0] or 0) + 1
                successes = int(row[1] or 0) + (1 if success else 0)
                errors = int(row[2] or 0) + (0 if success else 1)
                total_latency_ms = float(row[3] or 0.0) + (lat if lat is not None else 0.0)
                latency_count = int(row[4] or 0) + (1 if lat is not None else 0)
                last_error_code = (None if success else (str(error_code) if error_code else row[5]))
                last_failure_class = (None if success else (str(failure_class) if failure_class else row[6]))
                try:
                    counts = json.loads(row[7] or "{}")
                    if not isinstance(counts, dict):
                        counts = {}
                except Exception:
                    counts = {}
                digest = digest or str(row[8] or "")
                resp_model = resp_model or str(row[9] or "")
                fingerprint = fingerprint or str(row[10] or "")
            else:
                calls = 1
                successes = 1 if success else 0
                errors = 0 if success else 1
                total_latency_ms = lat if lat is not None else 0.0
                latency_count = 1 if lat is not None else 0
                last_error_code = None if success else (str(error_code) if error_code else None)
                last_failure_class = None if success else (str(failure_class) if failure_class else None)
                counts = {}
            if not success and failure_class:
                k = str(failure_class)
                counts[k] = int(counts.get(k, 0) or 0) + 1
            conn.execute(
                """
                INSERT INTO model_stats(provider, model, calls, successes, errors, total_latency_ms, latency_count, last_error_code, last_failure_class, failure_class_counts, model_digest, response_model, system_fingerprint, deployment_id, api_version, identity_updated_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(provider, model) DO UPDATE SET
                  calls=excluded.calls,
                  successes=excluded.successes,
                  errors=excluded.errors,
                  total_latency_ms=excluded.total_latency_ms,
                  latency_count=excluded.latency_count,
                  last_error_code=excluded.last_error_code,
                  last_failure_class=excluded.last_failure_class,
                  failure_class_counts=excluded.failure_class_counts,
                  model_digest=excluded.model_digest,
                  response_model=excluded.response_model,
                  system_fingerprint=excluded.system_fingerprint,
                  deployment_id=excluded.deployment_id,
                  api_version=excluded.api_version,
                  identity_updated_at=excluded.identity_updated_at,
                  updated_at=excluded.updated_at
                """,
                (
                    prov, mdl, calls, successes, errors, total_latency_ms, latency_count,
                    last_error_code, last_failure_class, json.dumps(counts, ensure_ascii=False, sort_keys=True),
                    digest, resp_model, fingerprint, dep_id, api_ver, (now if identity else 0.0), now,
                ),
            )
            if task_class:
                row_tc = conn.execute(
                    """
                    SELECT calls, successes, errors, total_latency_ms, latency_count, last_error_code, last_failure_class, failure_class_counts,
                           model_digest, response_model, system_fingerprint, deployment_id, api_version, identity_updated_at
                    FROM model_stats_task_class WHERE provider=? AND model=? AND task_class=?
                    """,
                    (prov, mdl, task_class),
                ).fetchone()
                row_tc = _reset_if_identity_changed(row_tc, 8, 9, 10)
                if row_tc:
                    tc_calls = int(row_tc[0] or 0) + 1
                    tc_successes = int(row_tc[1] or 0) + (1 if success else 0)
                    tc_errors = int(row_tc[2] or 0) + (0 if success else 1)
                    tc_total_latency_ms = float(row_tc[3] or 0.0) + (lat if lat is not None else 0.0)
                    tc_latency_count = int(row_tc[4] or 0) + (1 if lat is not None else 0)
                    tc_last_error_code = (None if success else (str(error_code) if error_code else row_tc[5]))
                    tc_last_failure_class = (None if success else (str(failure_class) if failure_class else row_tc[6]))
                    try:
                        tc_counts = json.loads(row_tc[7] or "{}")
                        if not isinstance(tc_counts, dict):
                            tc_counts = {}
                    except Exception:
                        tc_counts = {}
                    tc_digest = digest or str(row_tc[8] or "")
                    tc_resp = resp_model or str(row_tc[9] or "")
                    tc_fp = fingerprint or str(row_tc[10] or "")
                    tc_dep = dep_id or str(row_tc[11] or "")
                    tc_api = api_ver or str(row_tc[12] or "")
                else:
                    tc_calls = 1
                    tc_successes = 1 if success else 0
                    tc_errors = 0 if success else 1
                    tc_total_latency_ms = lat if lat is not None else 0.0
                    tc_latency_count = 1 if lat is not None else 0
                    tc_last_error_code = None if success else (str(error_code) if error_code else None)
                    tc_last_failure_class = None if success else (str(failure_class) if failure_class else None)
                    tc_counts = {}
                    tc_digest, tc_resp, tc_fp, tc_dep, tc_api = digest, resp_model, fingerprint, dep_id, api_ver
                if not success and failure_class:
                    k = str(failure_class)
                    tc_counts[k] = int(tc_counts.get(k, 0) or 0) + 1
                conn.execute(
                    """
                    INSERT INTO model_stats_task_class(provider, model, task_class, calls, successes, errors, total_latency_ms, latency_count, last_error_code, last_failure_class, failure_class_counts, model_digest, response_model, system_fingerprint, deployment_id, api_version, identity_updated_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(provider, model, task_class) DO UPDATE SET
                      calls=excluded.calls,
                      successes=excluded.successes,
                      errors=excluded.errors,
                      total_latency_ms=excluded.total_latency_ms,
                      latency_count=excluded.latency_count,
                      last_error_code=excluded.last_error_code,
                      last_failure_class=excluded.last_failure_class,
                      failure_class_counts=excluded.failure_class_counts,
                      model_digest=excluded.model_digest,
                      response_model=excluded.response_model,
                      system_fingerprint=excluded.system_fingerprint,
                      deployment_id=excluded.deployment_id,
                      api_version=excluded.api_version,
                      identity_updated_at=excluded.identity_updated_at,
                      updated_at=excluded.updated_at
                    """,
                    (
                        prov, mdl, task_class, tc_calls, tc_successes, tc_errors, tc_total_latency_ms, tc_latency_count,
                        tc_last_error_code, tc_last_failure_class, json.dumps(tc_counts, ensure_ascii=False, sort_keys=True),
                        tc_digest, tc_resp, tc_fp, tc_dep, tc_api, (now if (tc_digest or tc_fp or tc_resp) else 0.0), now,
                    ),
                )

    def record_model_success(self, provider: str, model: str, latency_ms: float | None = None, task_class: str | None = None) -> None:
        self.record_model_stat(provider=provider, model=model, success=True, latency_ms=latency_ms, task_class=task_class)

    def record_model_error(
        self,
        provider: str,
        model: str,
        error_code: str | None = None,
        failure_class: str | None = None,
        latency_ms: float | None = None,
        task_class: str | None = None,
    ) -> None:
        self.record_model_stat(
            provider=provider,
            model=model,
            success=False,
            latency_ms=latency_ms,
            error_code=error_code,
            failure_class=failure_class,
            task_class=task_class,
        )

    def get_model_stats(self, provider: str, model: str) -> ModelStatsRow | None:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                """
                SELECT provider, model, calls, successes, errors, total_latency_ms, latency_count, last_error_code, last_failure_class, failure_class_counts, updated_at
                FROM model_stats WHERE provider=? AND model=?
                """,
                (str(provider), str(model)),
            ).fetchone()
        if not row:
            return None
        try:
            counts = json.loads(row[9] or "{}")
            if not isinstance(counts, dict):
                counts = {}
        except Exception:
            counts = {}
        return ModelStatsRow(
            provider=str(row[0]), model=str(row[1]), calls=int(row[2] or 0), successes=int(row[3] or 0), errors=int(row[4] or 0),
            total_latency_ms=float(row[5] or 0.0), latency_count=int(row[6] or 0),
            last_error_code=(str(row[7]) if row[7] is not None else None),
            last_failure_class=(str(row[8]) if row[8] is not None else None),
            failure_class_counts={str(k): int(v) for k, v in counts.items()},
            updated_at=float(row[10] or 0.0),
        )

    def get_all_model_stats(self) -> list[ModelStatsRow]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT provider, model, calls, successes, errors, total_latency_ms, latency_count, last_error_code, last_failure_class, failure_class_counts, updated_at
                FROM model_stats ORDER BY provider, model
                """
            ).fetchall()
        out: list[ModelStatsRow] = []
        for row in rows:
            try:
                counts = json.loads(row[9] or "{}")
                if not isinstance(counts, dict):
                    counts = {}
            except Exception:
                counts = {}
            out.append(ModelStatsRow(
                provider=str(row[0]), model=str(row[1]), calls=int(row[2] or 0), successes=int(row[3] or 0), errors=int(row[4] or 0),
                total_latency_ms=float(row[5] or 0.0), latency_count=int(row[6] or 0),
                last_error_code=(str(row[7]) if row[7] is not None else None),
                last_failure_class=(str(row[8]) if row[8] is not None else None),
                failure_class_counts={str(k): int(v) for k, v in counts.items()},
                updated_at=float(row[10] or 0.0),
            ))
        return out

    def get_all_model_task_stats(
        self,
        *,
        provider: str | None = None,
        model: str | None = None,
        task_class: str | None = None,
    ) -> list[ModelTaskStatsRow]:
        q = """
            SELECT provider, model, task_class, calls, successes, errors, total_latency_ms, latency_count, last_error_code, last_failure_class, failure_class_counts, updated_at
            FROM model_stats_task_class
        """
        where = []
        params: list[object] = []
        if provider:
            where.append("provider=?")
            params.append(str(provider))
        if model:
            where.append("model=?")
            params.append(str(model))
        if task_class:
            where.append("task_class=?")
            params.append(str(task_class))
        if where:
            q += " WHERE " + " AND ".join(where)
        q += " ORDER BY provider, model, task_class"
        with self._lock, self._connect() as conn:
            rows = conn.execute(q, tuple(params)).fetchall()
        out: list[ModelTaskStatsRow] = []
        for row in rows:
            try:
                counts = json.loads(row[10] or "{}")
                if not isinstance(counts, dict):
                    counts = {}
            except Exception:
                counts = {}
            out.append(ModelTaskStatsRow(
                provider=str(row[0]), model=str(row[1]), task_class=str(row[2]),
                calls=int(row[3] or 0), successes=int(row[4] or 0), errors=int(row[5] or 0),
                total_latency_ms=float(row[6] or 0.0), latency_count=int(row[7] or 0),
                last_error_code=(str(row[8]) if row[8] is not None else None),
                last_failure_class=(str(row[9]) if row[9] is not None else None),
                failure_class_counts={str(k): int(v) for k, v in counts.items()},
                updated_at=float(row[11] or 0.0),
            ))
        return out
