"""
Data models for normalized service errors.

Adapted from utilities by Tuomas Lähteenmäki (MIT).
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class NormalizedError:
    code: str
    provider: str
    message: str | None = None
    temporary: bool = False  # The condition can clear without a configuration or account change.
    retryable: bool = False  # The same request may be retried after the applicable delay.
    http_status: int | None = None
    provider_code: str | None = None
    details: Mapping[str, Any] | None = None
    retry_after: float | None = None  # Seconds after receipt, when the provider supplied a delay.
    response_http_status: int | None = None  # Wire status when http_status came from the body.
