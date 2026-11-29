"""
Data models for normalized service errors.

Adapted from utilities by Tuomas Lähteenmäki (MIT).
"""

from dataclasses import dataclass
from typing import Any, Mapping, Optional


@dataclass(frozen=True)
class NormalizedError:
    code: str
    provider: str
    message: Optional[str] = None
    temporary: bool = False  # The condition can clear without a configuration or account change.
    retryable: bool = False  # The same request may be retried after the applicable delay.
    http_status: Optional[int] = None
    provider_code: Optional[str] = None
    details: Optional[Mapping[str, Any]] = None
    retry_after: Optional[float] = None  # Seconds after receipt, when the provider supplied a delay.
    response_http_status: Optional[int] = None  # Wire status when http_status came from the body.
