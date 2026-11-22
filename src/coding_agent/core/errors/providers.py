"""
Provider-specific error response definitions for coding-agent.

Adapted from utilities by Tuomas Lähteenmäki (MIT).
Includes generic OpenAI-compatible LLM API mappings.
The generic ErrorParser uses these definitions declaratively.
"""

from .codes import (
    ACCESS_DENIED,
    ALREADY_EXISTS,
    API_NOT_FOUND,
    AUTH_EXPIRED,
    AUTH_FAILED,
    INVALID_REQUEST,
    METHOD_NOT_ALLOWED,
    NOT_FOUND,
    QUOTA_EXCEEDED,
    RATE_LIMIT_EXCEEDED,
    REQUEST_TOO_LONG,
    SERVICE_UNAVAILABLE,
    TEXT_TOO_LONG,
    TIMEOUT,
)


LOCAL = {
    "failure_conditions": [
        {
            "path": ("error",),
            "operator": "exists",
        },
    ],
    "code_paths": (
        ("error", "code"),
    ),
    "message_paths": (
        ("error", "message"),
        ("error",),
    ),
    "error_codes": {
        400: INVALID_REQUEST,
        401: ACCESS_DENIED,
        402: ACCESS_DENIED,
        403: ACCESS_DENIED,
        408: TIMEOUT,
        413: TEXT_TOO_LONG,
        414: REQUEST_TOO_LONG,
        429: RATE_LIMIT_EXCEEDED,
        456: QUOTA_EXCEEDED,
        500: SERVICE_UNAVAILABLE,
        502: SERVICE_UNAVAILABLE,
        503: SERVICE_UNAVAILABLE,
        504: SERVICE_UNAVAILABLE,
    },
}


# --- OpenAI-compatible chat completion APIs (Ollama, OpenRouter, jne.) ---

OPENAI_COMPATIBLE = {
    "failure_conditions": [
        {
            "path": ("error",),
            "operator": "exists",
        },
    ],
    "code_paths": (
        ("error", "code"),
        ("error", "type"),
        ("code",),
    ),
    "message_paths": (
        ("error", "message"),
        ("message",),
        ("error",),
    ),
    "error_codes": {
        400: INVALID_REQUEST,
        401: AUTH_FAILED,
        403: ACCESS_DENIED,
        404: NOT_FOUND,
        408: TIMEOUT,
        409: ALREADY_EXISTS,
        413: REQUEST_TOO_LONG,
        429: RATE_LIMIT_EXCEEDED,
        500: SERVICE_UNAVAILABLE,
        502: SERVICE_UNAVAILABLE,
        503: SERVICE_UNAVAILABLE,
        504: SERVICE_UNAVAILABLE,
        "invalid_api_key": AUTH_FAILED,
        "authentication_error": AUTH_FAILED,
        "insufficient_quota": QUOTA_EXCEEDED,
        "rate_limit_exceeded": RATE_LIMIT_EXCEEDED,
        "rate_limit": RATE_LIMIT_EXCEEDED,
        "model_not_found": NOT_FOUND,
        "invalid_request_error": INVALID_REQUEST,
        "context_length_exceeded": REQUEST_TOO_LONG,
        "server_error": SERVICE_UNAVAILABLE,
    },
}

OLLAMA = OPENAI_COMPATIBLE
OPENROUTER = OPENAI_COMPATIBLE
GENERIC = OPENAI_COMPATIBLE

PROVIDER_CONFIGS = {
    "openai_compatible": OPENAI_COMPATIBLE,
    "ollama": OLLAMA,
    "openrouter": OPENROUTER,
    "generic": GENERIC,
    "local": LOCAL,
}
