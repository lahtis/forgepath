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
    AUTH_BLOCKED,
    AUTH_EXPIRED,
    AUTH_FAILED,
    CONCURRENCY_LIMIT_EXCEEDED,
    DAILY_LIMIT_EXCEEDED,
    ENDPOINT_UNAVAILABLE,
    INVALID_REQUEST,
    MISSING_SESSION_ID,
    MODEL_REQUIRES_PAID_PLAN,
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
    "embedded_status_paths": (),
    "message_paths": (
        ("error", "message"),
        ("error",),
    ),
    "error_codes": {
        400: INVALID_REQUEST,
        401: ACCESS_DENIED,
        402: QUOTA_EXCEEDED,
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
        {"path": ("type",), "operator": "eq", "value": "error"},
    ],
    "code_paths": (
        ("error", "code"),
        ("error", "type"),
        ("code",),
        ("type",),
        ("status",),
    ),
    "embedded_status_paths": (("code",), ("status",)),
    "message_paths": (
        ("error", "message"),
        ("message",),
        ("error",),
    ),
    "error_codes": {
        400: INVALID_REQUEST,
        401: AUTH_FAILED,
        402: QUOTA_EXCEEDED,
        403: ACCESS_DENIED,
        404: NOT_FOUND,
        408: TIMEOUT,
        409: ALREADY_EXISTS,
        413: REQUEST_TOO_LONG,
        422: INVALID_REQUEST,
        429: RATE_LIMIT_EXCEEDED,
        500: SERVICE_UNAVAILABLE,
        502: SERVICE_UNAVAILABLE,
        503: SERVICE_UNAVAILABLE,
        504: SERVICE_UNAVAILABLE,
        "invalid_api_key": AUTH_FAILED,
        "authentication_error": AUTH_FAILED,
        "missingsessionid": MISSING_SESSION_ID,
        "missing_session_id": MISSING_SESSION_ID,
        "FreeTierError": AUTH_BLOCKED,
        "FreeUsageLimitError": DAILY_LIMIT_EXCEEDED,
        "InsufficientBalanceError": QUOTA_EXCEEDED,
        "insufficient_quota": QUOTA_EXCEEDED,
        "insufficient_balance": QUOTA_EXCEEDED,
        "insufficient_credits": QUOTA_EXCEEDED,
        "payment_required": QUOTA_EXCEEDED,
        "credit_balance_exhausted": QUOTA_EXCEEDED,
        "billing_error": QUOTA_EXCEEDED,
        "model_requires_paid_plan": MODEL_REQUIRES_PAID_PLAN,
        "permission_error": ACCESS_DENIED,
        "endpoint_unavailable": ENDPOINT_UNAVAILABLE,
        "free_daily_limit_reached": DAILY_LIMIT_EXCEEDED,
        "concurrency_limit_reached": CONCURRENCY_LIMIT_EXCEEDED,
        "rate_limit_exceeded": RATE_LIMIT_EXCEEDED,
        "rate_limit_error": RATE_LIMIT_EXCEEDED,
        "rate_limit": RATE_LIMIT_EXCEEDED,
        "model_not_found": NOT_FOUND,
        "not_found_error": NOT_FOUND,
        "invalid_request_error": INVALID_REQUEST,
        "context_length_exceeded": REQUEST_TOO_LONG,
        "server_error": SERVICE_UNAVAILABLE,
        "api_error": SERVICE_UNAVAILABLE,
        "overloaded_error": SERVICE_UNAVAILABLE,
        "internal_error": SERVICE_UNAVAILABLE,
        "service_unavailable_error": SERVICE_UNAVAILABLE,
    },
    "status_messages": {422: {"endpoint is unavailable": ENDPOINT_UNAVAILABLE}},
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
