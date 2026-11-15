"""
Data models for normalized service errors.

Adapted from utilities by Tuomas Lähteenmäki (MIT).
"""

from dataclasses import dataclass
from typing import Any, Optional


@dataclass(frozen=True)
class NormalizedError:
    code: str
    provider: str
    message: Optional[str] = None
    temporary: bool = False
    retryable: bool = False
    http_status: Optional[int] = None
    provider_code: Optional[str] = None
    details: Optional[Any] = None
