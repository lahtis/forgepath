"""Failure classification helpers for routing/escalation policy.

Provider/transport failures are classified from NormalizedError.
Content/format failures are classified by orchestrator/guard stages.
"""

from __future__ import annotations

from typing import Any

# Provider/transport failure classes
PROVIDER_TRANSIENT = "provider_transient"
PROVIDER_PERMANENT_MODEL = "provider_permanent_model"
PROVIDER_AUTH = "provider_auth"
PROVIDER_REQUEST_SHAPE = "provider_request_shape"
PROVIDER_UNKNOWN = "provider_unknown"

# Content/format failure classes (orchestrator/validation)
CONTENT_INVALID_DIFF = "invalid_diff"
CONTENT_PATCH_CHECK_FAILED = "patch_check_failed"
CONTENT_APPLY_CONTEXT_MISMATCH = "apply_context_mismatch"
CONTENT_EMPTY_PATCH = "empty_patch"
CONTENT_INVALID_EDIT_JSON = "invalid_edit_json"
CONTENT_EDIT_CHECK_FAILED = "edit_check_failed"
CONTENT_COVERAGE_MISSING = "coverage_missing"

PERMANENT_MODEL_CODES = {
    "NOT_FOUND",
    "MODEL_NOT_FOUND",
    "INVALID_REQUEST",
    "INVALID_REQUEST_ERROR",
}
AUTH_CODES = {
    "AUTHENTICATION_ERROR",
    "PERMISSION_DENIED",
    "AUTH_FAILED",
    "ACCESS_DENIED",
}


def classify_provider_error(norm: Any) -> str:
    """Classify a NormalizedError-like object into a policy failure class."""
    code = str(getattr(norm, "code", "") or "").upper()
    status = getattr(norm, "http_status", None)
    temporary = bool(getattr(norm, "temporary", False))
    retryable = bool(getattr(norm, "retryable", False))

    if status == 404 or code in PERMANENT_MODEL_CODES or "MODEL_NOT_FOUND" in code:
        return PROVIDER_PERMANENT_MODEL
    if status in {401, 403} or code in AUTH_CODES:
        return PROVIDER_AUTH
    if status == 400 and not (temporary or retryable):
        return PROVIDER_REQUEST_SHAPE
    is_5xx = isinstance(status, int) and 500 <= status < 600
    if temporary or retryable or is_5xx or status == 429 or code == "UNKNOWN_ERROR":
        return PROVIDER_TRANSIENT
    return PROVIDER_UNKNOWN
