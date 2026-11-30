"""
Provider-specific error response definitions for forgepath.

Adapted from utilities by Tuomas Lähteenmäki (MIT).
Includes generic OpenAI-compatible LLM API mappings.
The generic ErrorParser uses these definitions declaratively.
"""

from urllib.parse import urlsplit

from ..rate_limits import MISTRAL_API_HOSTS
from .codes import (
    ACCESS_DENIED,
    ALREADY_EXISTS,
    AUTH_BLOCKED,
    AUTH_FAILED,
    CONCURRENCY_LIMIT_EXCEEDED,
    DAILY_LIMIT_EXCEEDED,
    ENDPOINT_UNAVAILABLE,
    INVALID_REQUEST,
    MISSING_SESSION_ID,
    MODEL_REQUIRES_PAID_PLAN,
    NOT_FOUND,
    QUOTA_EXCEEDED,
    RATE_LIMIT_EXCEEDED,
    REQUEST_CANCELLED,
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
        499: REQUEST_CANCELLED,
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
        499: REQUEST_CANCELLED,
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

COHERE = {
    **OPENAI_COMPATIBLE,
    "code_paths": (
        *OPENAI_COMPATIBLE["code_paths"],
        ("id",),
    ),
    "message_paths": (
        *OPENAI_COMPATIBLE["message_paths"],
    ),
    "error_codes": {
        **OPENAI_COMPATIBLE["error_codes"],
        "request_cancelled": REQUEST_CANCELLED,
        "cancelled": REQUEST_CANCELLED,
        "too_many_requests": RATE_LIMIT_EXCEEDED,
        "payment_required": QUOTA_EXCEEDED,
        "billing_limit_reached": QUOTA_EXCEEDED,
    },
    "status_messages": {
        **OPENAI_COMPATIBLE.get("status_messages", {}),
        400: {
            "too many tokens": REQUEST_TOO_LONG,
            "context length": REQUEST_TOO_LONG,
            "prompt is too long": REQUEST_TOO_LONG,
            "size limit exceeded": REQUEST_TOO_LONG,
            "invalid json syntax": INVALID_REQUEST,
            "schema must be an object": INVALID_REQUEST,
            "required field name not found in properties": INVALID_REQUEST,
            "property title must have a type": INVALID_REQUEST,
            "response_format is not supported with rag": INVALID_REQUEST,
            "not supported with rag functionality": INVALID_REQUEST,
            "not supported by the generate api": INVALID_REQUEST,
            "not supported by the provided model": INVALID_REQUEST,
            "not ready for serving": ENDPOINT_UNAVAILABLE,
            "user is not authenticated for connector": ACCESS_DENIED,
            "invalid api version was passed in": INVALID_REQUEST,
            "embedding_types parameter is required": INVALID_REQUEST,
            "a model parameter is required for this endpoint": INVALID_REQUEST,
            "cannot have duplicate tool ids": INVALID_REQUEST,
            "tool call id must be provided with tool message": INVALID_REQUEST,
            "tool call id not found in previous tool calls": INVALID_REQUEST,
            "tool call must be of type function": INVALID_REQUEST,
            "multi step limit reached": INVALID_REQUEST,
            "invalid request": INVALID_REQUEST,
        },
        402: {
            "billing": QUOTA_EXCEEDED,
            "payment method": QUOTA_EXCEEDED,
        },
        429: {
            "trial token rate limit exceeded": RATE_LIMIT_EXCEEDED,
            "trial key": RATE_LIMIT_EXCEEDED,
            "per minute request limit": RATE_LIMIT_EXCEEDED,
            "please wait and try again later": RATE_LIMIT_EXCEEDED,
            "rate limit": RATE_LIMIT_EXCEEDED,
        },
        499: {
            "request cancelled": REQUEST_CANCELLED,
            "cancelled": REQUEST_CANCELLED,
        },
    },
}

OLLAMA = OPENAI_COMPATIBLE
OPENROUTER = OPENAI_COMPATIBLE
GENERIC = OPENAI_COMPATIBLE

MISTRAL_CAPACITY_CODES = frozenset({"3505", "3801"})

MISTRAL = {
    **OPENAI_COMPATIBLE,
    "failure_conditions": (
        *OPENAI_COMPATIBLE["failure_conditions"],
        {"path": ("object",), "operator": "in", "value": ("error", "Error")},
        {"path": ("detail",), "operator": "exists"},
    ),
    "code_paths": (
        ("error", "code"), ("code",), ("error", "type"), ("type",), ("status",),
    ),
    "prefer_numeric_subcodes": True,
    "marked_status_paths": (
        (("object",), ("raw_status_code",)),
        (("error",), ("error", "raw_status_code")),
    ),
    "message_paths": (("error", "message"), ("message",), ("detail",), ("error",)),
    "error_codes": {
        **OPENAI_COMPATIBLE["error_codes"],
        **dict.fromkeys(("1000", "1100", "3505", "3800", "3801"), SERVICE_UNAVAILABLE),
        **dict.fromkeys(("2300", "2301", "2302", "2303", "2304", "2308"), QUOTA_EXCEEDED),
        **dict.fromkeys(("1500", "3051", "3054"), INVALID_REQUEST),
        "1300": RATE_LIMIT_EXCEEDED,
        "3059": REQUEST_TOO_LONG,
        "backend_out_of_capacity": SERVICE_UNAVAILABLE,
        "rate_limited": RATE_LIMIT_EXCEEDED,
    },
}

PROVIDER_CONFIGS = {
    "openai_compatible": OPENAI_COMPATIBLE,
    "ollama": OLLAMA,
    "openrouter": OPENROUTER,
    "generic": GENERIC,
    "local": LOCAL,
    "mistral": MISTRAL,
    "cohere": COHERE,
}


def is_ollama_endpoint(name: str, base_url: str, *, provider_type: str = "") -> bool:
    """Identify Ollama by its configured type, name, hostname or default port."""
    if provider_type.casefold() == "ollama" or "ollama" in name.casefold():
        return True
    try:
        url = urlsplit(base_url)
        return "ollama" in (url.hostname or "").split(".") or url.port == 11434
    except ValueError:
        return False


def provider_error_config(name: str, base_url: str):
    """Resolve provider rules for both HTTP failures and JSON error bodies."""
    name = name.casefold()
    base = base_url.casefold()
    try:
        host = urlsplit(base).hostname
    except ValueError:
        host = None
    if host in MISTRAL_API_HOSTS:
        return MISTRAL
    if host in {"api.cohere.ai", "api.cohere.com"} or "cohere" in name or "cohere" in base:
        return COHERE
    if name == "local" or name.startswith(("local-", "local_")):
        return LOCAL
    for key in ("openai_compatible", "ollama", "openrouter", "generic"):
        if key in name or key in base:
            return PROVIDER_CONFIGS[key]
    return MISTRAL if name == "mistral" else OPENAI_COMPATIBLE
