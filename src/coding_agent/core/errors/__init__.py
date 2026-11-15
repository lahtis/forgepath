"""
Error handling for coding-agent (normalized errors, parsing, provider definitions).

Adapted from utilities by Tuomas Lähteenmäki (MIT).
Provides provider-independent normalization for HTTP/transport/response errors
and configurable provider response parsing.
"""

from .models import NormalizedError
from .parser import ErrorParser
from .providers import OPENAI_COMPATIBLE, PROVIDER_CONFIGS

__all__ = [
    "ErrorParser",
    "NormalizedError",
    "OPENAI_COMPATIBLE",
    "PROVIDER_CONFIGS",
]
