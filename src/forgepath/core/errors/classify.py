"""Failure classification helpers for routing/escalation policy.

Provider/transport failures are classified from NormalizedError.
Content/format failures are classified by orchestrator/guard stages.
"""

from __future__ import annotations

from typing import Any

from . import codes

# Provider/transport failure classes
PROVIDER_TRANSIENT = "provider_transient"
PROVIDER_PERMANENT_MODEL = "provider_permanent_model"
PROVIDER_AUTH = "provider_auth"
PROVIDER_REQUEST_SHAPE = "provider_request_shape"
PROVIDER_QUOTA = "provider_quota"
PROVIDER_DAILY_LIMIT = "provider_daily_limit"
PROVIDER_RATE_LIMIT = "provider_rate_limit"
PROVIDER_CONCURRENCY_LIMIT = "provider_concurrency_limit"
PROVIDER_UNKNOWN = "provider_unknown"

# Content/format failure classes (orchestrator/validation)
CONTENT_INVALID_DIFF = "invalid_diff"
CONTENT_PATCH_CHECK_FAILED = "patch_check_failed"
CONTENT_APPLY_CONTEXT_MISMATCH = "apply_context_mismatch"
CONTENT_EMPTY_PATCH = "empty_patch"
CONTENT_INVALID_EDIT_JSON = "invalid_edit_json"
CONTENT_EDIT_CHECK_FAILED = "edit_check_failed"
CONTENT_COVERAGE_MISSING = "coverage_missing"

PROVIDER_CODE_CLASSES = {
    codes.NOT_FOUND: PROVIDER_PERMANENT_MODEL,
    codes.MODEL_REQUIRES_PAID_PLAN: PROVIDER_PERMANENT_MODEL,
    codes.MISSING_SESSION_ID: PROVIDER_AUTH,
    codes.AUTH_FAILED: PROVIDER_AUTH,
    codes.AUTH_EXPIRED: PROVIDER_AUTH,
    codes.AUTH_BLOCKED: PROVIDER_AUTH,
    codes.ACCESS_DENIED: PROVIDER_AUTH,
    codes.INVALID_REQUEST: PROVIDER_REQUEST_SHAPE,
    codes.REQUEST_TOO_LONG: PROVIDER_REQUEST_SHAPE,
    codes.TEXT_TOO_LONG: PROVIDER_REQUEST_SHAPE,
    codes.METHOD_NOT_ALLOWED: PROVIDER_REQUEST_SHAPE,
    codes.ALREADY_EXISTS: PROVIDER_REQUEST_SHAPE,
    codes.QUOTA_EXCEEDED: PROVIDER_QUOTA,
    codes.DAILY_LIMIT_EXCEEDED: PROVIDER_DAILY_LIMIT,
    codes.RATE_LIMIT_EXCEEDED: PROVIDER_RATE_LIMIT,
    codes.CONCURRENCY_LIMIT_EXCEEDED: PROVIDER_CONCURRENCY_LIMIT,
    codes.ENDPOINT_UNAVAILABLE: PROVIDER_TRANSIENT,
    codes.NETWORK_ERROR: PROVIDER_TRANSIENT,
    codes.LOCAL_CONNECTION_FAILED: PROVIDER_TRANSIENT,
    codes.SERVICE_UNAVAILABLE: PROVIDER_TRANSIENT,
    codes.TIMEOUT: PROVIDER_TRANSIENT,
    codes.REQUEST_CANCELLED: PROVIDER_TRANSIENT,
}


def classify_provider_error(norm: Any) -> str:
    """Classify a NormalizedError-like object into a policy failure class."""
    code = str(getattr(norm, "code", "") or "").upper()
    status = getattr(norm, "http_status", None)
    temporary = bool(getattr(norm, "temporary", False))
    retryable = bool(getattr(norm, "retryable", False))

    if code in PROVIDER_CODE_CLASSES:
        return PROVIDER_CODE_CLASSES[code]
    if status in {402, 456}:
        return PROVIDER_QUOTA
    if status == 429:
        return PROVIDER_RATE_LIMIT
    if status == 404:
        return PROVIDER_PERMANENT_MODEL
    if status in {401, 403}:
        return PROVIDER_AUTH
    if status in {400, 405, 409, 413, 414, 422}:
        return PROVIDER_REQUEST_SHAPE
    is_5xx = isinstance(status, int) and 500 <= status < 600
    if temporary or retryable or is_5xx or status in {408, 499}:
        return PROVIDER_TRANSIENT
    return PROVIDER_UNKNOWN
