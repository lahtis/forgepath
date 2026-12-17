"""Rate-limit observations and routing hints for provider/model pairs."""

from __future__ import annotations

import math
import re
import time
from collections import deque
from collections.abc import Mapping
from dataclasses import dataclass, fields
from datetime import UTC, datetime
from email.message import Message
from email.utils import parsedate_to_datetime
from threading import Lock
from urllib.parse import urlsplit

DIMENSIONS = ("requests", "tokens", "input_tokens", "output_tokens", "project_tokens")
MISTRAL_API_HOSTS = frozenset({"api.mistral.ai", "api.eu.mistral.ai", "api.us.mistral.ai"})
_FIELDS = ("limit", "remaining", "reset")
_REQUEST_DAY_HEADERS = {field: f"x-ratelimit-{field}-requests-day" for field in _FIELDS}
_MISTRAL_WINDOWS = (
    ("req-second", "requests", 1),
    ("req-minute", "requests", 60),
    ("tokens-minute", "tokens", 60),
    ("tokens-month", "tokens_month", None),
)
_DURATION = re.compile(r"(?:[0-9]+(?:\.[0-9]+)?(?:ms|[dhms]))+")
_DURATION_PART = re.compile(r"([0-9]+(?:\.[0-9]+)?)(ms|[dhms])")
_SECONDS = {"d": 86400, "h": 3600, "m": 60, "s": 1, "ms": .001}


def _header_names(dimension: str, field: str) -> tuple[str, ...]:
    name = dimension.replace("_", "-")
    explicit = (
        f"x-ratelimit-{field}-{name}",
        f"anthropic-ratelimit-{name}-{field}",
        f"ratelimit-{field}-{name}",
        f"x-rate-limit-{field}-{name}",
    )
    if dimension == "requests":
        return (*explicit, f"x-ratelimit-{field}", f"ratelimit-{field}", f"x-rate-limit-{field}")
    return explicit


_HEADER_NAMES = {
    (dimension, field): _header_names(dimension, field)
    for dimension in DIMENSIONS
    for field in _FIELDS
}
QUOTA_TRACE_KEYS = frozenset(
    name for names in _HEADER_NAMES.values() for name in names
) | {f"{dimension}_{field}" for dimension in DIMENSIONS for field in _FIELDS} | {
    f"x-ratelimit-{field}-{suffix}"
    for suffix, _, _ in _MISTRAL_WINDOWS for field in ("limit", "remaining")
} | set(_REQUEST_DAY_HEADERS.values())


def extract_rate_limit_headers(headers: Mapping[str, str] | Message | None) -> dict[str, str]:
    """Keep only quota/retry headers. Preserve duplicate values as an ambiguous list."""
    result: dict[str, str] = {}
    if headers is None:
        return result
    for name, value in headers.items():
        key = name.casefold()
        if any(marker in key for marker in ("ratelimit", "rate-limit", "retry-after")):
            result[key] = f"{result[key]}, {value}" if key in result else value
    return result


def parse_retry_after(value: str | None, now: float) -> float | None:
    if not value:
        return None
    value = value.strip()
    if re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", value):
        seconds = float(value)
        return seconds if math.isfinite(seconds) else None
    if value.count(",") > 1:
        return None
    try:
        date = parsedate_to_datetime(value)
        if date.tzinfo is None:
            date = date.replace(tzinfo=UTC)
        return max(0.0, date.timestamp() - now)
    except (ValueError, TypeError, OverflowError, OSError):
        return None


def _reset_at(value: str, now: float) -> float | None:
    value = value.strip()
    if _DURATION.fullmatch(value):
        parts = _DURATION_PART.findall(value)
        units = [_SECONDS[unit] for _, unit in parts]
        if units != sorted(set(units), reverse=True):
            return None
        stamp = now + sum(float(number) * _SECONDS[unit] for number, unit in parts)
    elif re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", value):
        number = float(value)
        if 1_000_000_000 <= number < 10_000_000_000:
            stamp = number
        elif number < 366 * 86400:
            stamp = now + number
        else:
            return None
    else:
        try:
            date = datetime.fromisoformat(value)
            if date.tzinfo is None:
                return None
            stamp = date.timestamp()
        except (ValueError, OverflowError, OSError):
            return None
    return stamp if math.isfinite(stamp) else None


def parse_token_count(value: object) -> int | None:
    if isinstance(value, str) and re.fullmatch(r"[0-9]{1,18}", value.strip()):
        return int(value)
    if type(value) is int and value >= 0:
        return value
    return None


@dataclass(frozen=True)
class RateLimitConfig:
    enabled: bool = False
    reserve_fraction: float = 0.10
    min_requests: int = 0
    min_tokens: int = 0
    priority_weight: float = 0.10
    cost_weight: float = 0.10
    latency_weight: float = 0.10
    reset_weight: float = 0.05
    max_wait_seconds: float = 30.0
    max_retries: int = 2
    use_provider_files: bool = False
    download_provider_files: bool = False
    limits_dir: str = "limits"

    @classmethod
    def from_dict(cls, raw: object) -> RateLimitConfig:
        if not isinstance(raw, dict):
            raise ValueError("agent.rate_limits must be a table")
        defaults = cls()
        values = {}
        for field in fields(cls):
            default = getattr(defaults, field.name)
            value = raw.get(field.name, default)
            if type(default) is float:
                valid = type(value) in (int, float) and 0 <= value < math.inf
            elif type(default) is str:
                valid = isinstance(value, str) and bool(value.strip())
            elif type(default) is bool:
                valid = type(value) is bool
            else:
                valid = type(value) is int and value >= 0
            if not valid or (field.name == "reserve_fraction" and value >= 1):
                raise ValueError(f"Invalid agent.rate_limits.{field.name}: {value!r}")
            values[field.name] = value
        return cls(**values)


@dataclass(frozen=True)
class QuotaWindow:
    limit: int | None
    remaining: int | None
    reset: float | None
    period_seconds: int | None = None


@dataclass(frozen=True)
class QuotaSnapshot:
    observed_at: float
    windows: tuple[QuotaWindow, ...]
    retry_after: float | None
    named_windows: tuple[tuple[str, QuotaWindow], ...] = ()

    @classmethod
    def from_headers(
        cls, headers: dict[str, str], now: float, *, endpoint: str = "", mistral: bool = False,
    ) -> QuotaSnapshot:
        retry_after = parse_retry_after(headers.get("retry-after"), now)
        day = QuotaWindow(
            parse_token_count(headers.get(_REQUEST_DAY_HEADERS["limit"])),
            parse_token_count(headers.get(_REQUEST_DAY_HEADERS["remaining"])),
            _reset_at(headers.get(_REQUEST_DAY_HEADERS["reset"], ""), now),
            86400,
        )
        day_windows = (("requests", day),) if any(
            value is not None for value in (day.limit, day.remaining, day.reset)
        ) else ()
        try:
            host = urlsplit(endpoint).hostname
        except ValueError:
            host = None
        if mistral or host in MISTRAL_API_HOSTS:
            # Mistral's unsuffixed headers do not tell us the unit or period.
            named_windows = tuple(
                (dimension, QuotaWindow(
                    parse_token_count(headers.get(f"x-ratelimit-limit-{suffix}")),
                    parse_token_count(headers.get(f"x-ratelimit-remaining-{suffix}")),
                    None,
                    period,
                ))
                for suffix, dimension, period in _MISTRAL_WINDOWS
            )
            return cls(now, (QuotaWindow(None, None, None),) * len(DIMENSIONS), retry_after, (*named_windows, *day_windows))

        def read(dimension, field, parse, period):
            names = _HEADER_NAMES[dimension, field]
            for header in names[:1] if period is not None else names:
                if header in headers:
                    return parse(headers[header])
            return None

        windows = []
        for dimension in DIMENSIONS:
            period = None
            if dimension == "requests" and day_windows and host != "api.groq.com":
                period = 60
            elif host == "api.groq.com" and dimension in {"requests", "tokens"} and any(
                _HEADER_NAMES[dimension, field][0] in headers for field in _FIELDS
            ):
                period = 86400 if dimension == "requests" else 60
            windows.append(
                QuotaWindow(
                    read(dimension, "limit", parse_token_count, period),
                    read(dimension, "remaining", parse_token_count, period),
                    read(dimension, "reset", lambda value: _reset_at(value, now), period),
                    period,
                )
            )
        return cls(now, tuple(windows), retry_after, day_windows)

    def observed_windows(self) -> list[tuple[str, QuotaWindow]]:
        return [
            (dimension, window)
            for dimension, window in (*zip(DIMENSIONS, self.windows, strict=True), *self.named_windows)
            if any(value is not None for value in (window.limit, window.remaining, window.reset))
        ]

    def has_long_exhaustion(self) -> bool:
        return any(
            window.limit == 0 or (dimension == "tokens_month" and window.remaining == 0)
            for dimension, window in self.named_windows
        )

    def trace_fields(self) -> dict:
        return {
            **{
                f"{dimension}_{field}": getattr(window, field)
                for dimension, window in zip(DIMENSIONS, self.windows, strict=True)
                for field in _FIELDS
            },
            "retry_after": self.retry_after,
            "observed_at": self.observed_at,
            "windows": [
                {
                    "dimension": dimension,
                    "period_seconds": window.period_seconds,
                    "limit": window.limit,
                    "remaining": window.remaining,
                    "reset_at": window.reset,
                    "source": "response_header",
                    "scope": "unknown",
                }
                for dimension, window in self.observed_windows()
            ],
        }

    def rate_limit_delay(self) -> float | None:
        waits = [
            window.reset - self.observed_at
            for _, window in self.observed_windows()
            if window.remaining == 0 and window.reset is not None
            and window.reset > self.observed_at
        ]
        if self.retry_after is not None:
            waits.append(self.retry_after)
        return max(waits, default=None)


@dataclass(frozen=True)
class QuotaHint:
    wait_seconds: float = 0.0
    below_reserve: bool = False
    headroom: float = 0.5
    reset_penalty: float = 0.0
    long_exhausted: bool = False


@dataclass(frozen=True)
class _Observation:
    snapshot: QuotaSnapshot
    started_at: float
    observed_monotonic: float
    cooldown: float


@dataclass(eq=False)
class RequestReservation:
    started: float


@dataclass(eq=False)
class TokenReservation:
    amount: int
    expires: float
    uncertain: bool = True
    balance: bool = False


QuotaKey = tuple[str, str, str]
RequestWindow = tuple[QuotaKey, int, int]
TokenWindow = tuple[QuotaKey, int, int, float]
RequestHold = tuple[deque[RequestReservation], RequestReservation]


class RateLimitTracker:
    def __init__(self, state_db=None, *, clock=None) -> None:
        self._clock = time if clock is None else clock
        self._state_db = state_db
        self._lock = Lock()
        self._snapshots: dict[tuple[str, str, str], _Observation] = {}
        self._blocked_until: dict[tuple[str, str, str], float] = {}
        self._token_entries: dict[tuple[tuple[str, str, str], int], list[TokenReservation]] = {}
        self._request_times: dict[tuple[tuple[str, str, str], int], deque[RequestReservation]] = {}

    @property
    def shared_requests(self) -> bool:
        return self._state_db is not None

    def request_window_status(self, window: RequestWindow) -> tuple[int, float | None]:
        key, period, limit = window
        wall = self._clock.time()
        if self._state_db is not None:
            expires = self._state_db.request_window_expirations(key, period, wall)
        else:
            with self._lock:
                now = self._clock.monotonic()
                expires = [
                    wall + (stamp.started + period - now)
                    for stamp in self._request_times.get((key, period), ())
                    if stamp.started > now - period
                ]
        remaining = max(0, limit - len(expires))
        return remaining, expires[-limit] if not remaining and 0 < limit <= len(expires) else None

    def reserve_requests(
        self, windows: list[tuple[tuple[str, str, str], int, int]],
    ) -> float:
        return self.reserve(windows, [], 0)[0]

    def reserve(
        self, windows: list[RequestWindow], budgets: list[TokenWindow], amount: int,
    ) -> tuple[float, str, list[RequestHold] | str, list[TokenReservation]]:
        """Reserve request and token windows together under the same lock."""
        if self._state_db is not None:
            now, wall = self._clock.monotonic(), self._clock.time()
            wait, reason, reservation = self._state_db.reserve_quota(
                windows, [(key, period, limit, wall + reset - now) for key, period, limit, reset in budgets], amount,
            )
            return wait, reason, reservation or [], [TokenReservation(amount, reset) for _, _, _, reset in budgets] if reservation else []
        with self._lock:
            now = self._clock.monotonic()
            wait, reason = 0.0, ""
            active = []
            for key, period, limit in dict.fromkeys(windows):
                if limit == 0:
                    return math.inf, "request_quota", [], []
                times = self._request_times.setdefault((key, period), deque())
                while times and times[0].started <= now - period:
                    times.popleft()
                if len(times) >= limit and times[-limit].started + period - now > wait:
                    wait, reason = times[-limit].started + period - now, "request_quota"
                active.append(times)
            token_entries = []
            for key, period, limit, reset in budgets:
                blocked = self._blocked_until.get(key, 0.0) - now
                if blocked > wait:
                    wait, reason = blocked, "shared_quota_cooldown"
                entries = self._token_entries.setdefault((key, period), [])
                entries[:] = [entry for entry in entries if entry.expires > now]
                used = sum(entry.amount for entry in entries)
                if used + amount > limit:
                    ready = math.inf
                    if amount <= limit:
                        for entry in sorted(entries, key=lambda entry: entry.expires):
                            used -= entry.amount
                            if used + amount <= limit:
                                ready = entry.expires - now
                                break
                    if ready > wait:
                        wait, reason = ready, "weighted_token_budget"
                token_entries.append((entries, TokenReservation(amount, reset)))
            if wait:
                return wait, reason, [], []
            stamp = RequestReservation(now)
            for times in active:
                times.append(stamp)
            for entries, entry in token_entries:
                entries.append(entry)
            return 0.0, "", [(times, stamp) for times in active], [entry for _, entry in token_entries]

    def settle(
        self, requests: list[RequestHold] | str, tokens: list[TokenReservation], *,
        actual: int | None = None, unsent: bool = False, rejected: bool = False,
    ) -> None:
        if isinstance(requests, str):
            self._state_db.settle_quota(requests, actual=actual, unsent=unsent, rejected=rejected)
            if unsent or rejected or actual is not None:
                for entry in tokens:
                    entry.uncertain = False
            return
        with self._lock:
            if unsent:
                for times, stamp in requests:
                    if stamp in times:
                        times.remove(stamp)
            for entry in tokens:
                if unsent or rejected or actual is not None:
                    entry.amount = 0 if unsent or rejected else actual
                    entry.uncertain = False

    def block_budget(self, key: QuotaKey, delay: float) -> None:
        if delay <= 0:
            return
        if self._state_db is not None:
            self._state_db.block_quota_budget(key, delay)
            return
        with self._lock:
            self._blocked_until[key] = max(self._blocked_until.get(key, 0), self._clock.monotonic() + delay)

    def reconcile_tokens(
        self, key: QuotaKey, period: int, remaining: int, limit: int,
        covered: list[TokenReservation], reset: float,
    ) -> None:
        """Use an authoritative balance and only discard entries it explicitly covers."""
        with self._lock:
            entries = self._token_entries.setdefault((key, period), [])
            entries[:] = [
                entry for entry in entries
                if entry.expires > self._clock.monotonic() and not entry.balance and entry not in covered
            ]
            entries.append(TokenReservation(max(0, limit - remaining), reset, uncertain=False, balance=True))

    def observe(
        self, key: tuple[str, str, str], snapshot: QuotaSnapshot, started_at: float,
        cooldown: float = 0.0,
    ) -> None:
        with self._lock:
            now = self._clock.monotonic()
            previous = self._snapshots.get(key)
            if previous is None or started_at >= previous.started_at:
                if previous is not None:
                    reported = {
                        (dimension, window.period_seconds)
                        for dimension, window in snapshot.observed_windows()
                    }
                    active = tuple(
                        (dimension, window)
                        for dimension, window in previous.snapshot.observed_windows()
                        if dimension == "requests" and window.period_seconds in (60, 86400)
                        and window.reset is not None and window.reset > snapshot.observed_at
                        and (dimension, window.period_seconds) not in reported
                    )
                    if active:
                        snapshot = QuotaSnapshot(
                            snapshot.observed_at, snapshot.windows, snapshot.retry_after,
                            (*snapshot.named_windows, *active),
                        )
                self._snapshots[key] = _Observation(snapshot, started_at, now, cooldown)
            blocked_until = self._blocked_until.get(key, 0.0)
            if cooldown > 0:
                self._blocked_until[key] = max(blocked_until, now + cooldown)
            elif blocked_until <= now:
                self._blocked_until.pop(key, None)

    def hint(self, key: tuple[str, str, str], config: RateLimitConfig) -> QuotaHint:
        with self._lock:
            now_mono = self._clock.monotonic()
            observed = self._snapshots.get(key)
            cooldown = self._blocked_until.get(key, 0.0) - now_mono
        wait = max(0.0, cooldown)
        if observed is None:
            return QuotaHint(wait_seconds=wait)

        snapshot = observed.snapshot
        now = snapshot.observed_at + (now_mono - observed.observed_monotonic)
        below_reserve = False
        ratios: list[float] = []
        reset_penalty = 0.0
        for dimension, window in snapshot.observed_windows():
            if dimension == "tokens_month" and window.reset is None:
                # A calendar window has no reliable expiration without a reset.
                continue
            expires = (
                window.reset if window.reset is not None
                else snapshot.observed_at + (
                    observed.cooldown
                    or (window.period_seconds if snapshot.named_windows and window.period_seconds != 86400 else None)
                    or 60
                )
            )
            remaining = window.remaining
            if remaining is None or expires <= now:
                continue
            if remaining == 0:
                wait = max(wait, expires - now)
            minimum = config.min_requests if dimension == "requests" else config.min_tokens
            if window.limit:
                ratio = min(1.0, remaining / window.limit)
                below_reserve |= ratio < config.reserve_fraction
            else:
                reference = 50 if dimension == "requests" else 1000
                ratio = remaining / (remaining + reference)
            ratios.append(ratio)
            if window.reset is not None:
                seconds_to_reset = window.reset - now
                reset_penalty = max(reset_penalty, (1 - ratio) * seconds_to_reset / (seconds_to_reset + 60))
            below_reserve |= remaining < minimum
        # Briefly reuse a confirmed denial without inventing a billing-cycle reset.
        long_exhausted = now_mono - observed.observed_monotonic < 60 and snapshot.has_long_exhaustion()
        return QuotaHint(wait, below_reserve, min(ratios, default=0.5), reset_penalty, long_exhausted)
