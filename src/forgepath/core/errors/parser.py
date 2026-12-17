"""
Provider-independent error parser.

Adapted from utilities by Tuomas Lähteenmäki (MIT).
Parses HTTP responses, provider payloads and exceptions using declarative
provider definitions and normalizes them into NormalizedError.
"""

import json
import socket
import ssl
import time
import urllib.error
from collections.abc import Mapping, Sequence
from typing import Any

from ..rate_limits import parse_retry_after
from ..redaction import redact_mapping, scrub_secret_text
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
    INVALID_CONTENT_TYPE,
    INVALID_REQUEST,
    INVALID_RESPONSE,
    LANG_PAIR_UNSUPPORTED,
    LANG_UNSUPPORTED,
    LOCAL_CONNECTION_FAILED,
    METHOD_NOT_ALLOWED,
    NETWORK_ERROR,
    NOT_FOUND,
    QUOTA_EXCEEDED,
    RATE_LIMIT_EXCEEDED,
    REQUEST_CANCELLED,
    REQUEST_TOO_LONG,
    RESPONSE_TOO_LARGE,
    SECURITY_VIOLATION,
    SERVICE_UNAVAILABLE,
    TEXT_TOO_LONG,
    TIMEOUT,
    UNKNOWN_ERROR,
)
from .models import NormalizedError


def is_http_error_status(value: object) -> bool:
    """Recognize a 4xx or 5xx status in numeric or numeric-string form."""
    if isinstance(value, str):
        try:
            value = int(value)
        except ValueError:
            return False
    return isinstance(value, int) and 400 <= value <= 599


DEFAULT_HTTP_CODES = {
    400: INVALID_REQUEST,
    401: AUTH_FAILED,
    402: QUOTA_EXCEEDED,
    403: ACCESS_DENIED,
    404: NOT_FOUND,
    405: METHOD_NOT_ALLOWED,
    408: TIMEOUT,
    409: ALREADY_EXISTS,
    413: TEXT_TOO_LONG,
    414: REQUEST_TOO_LONG,
    422: INVALID_REQUEST,
    429: RATE_LIMIT_EXCEEDED,
    456: QUOTA_EXCEEDED,
    499: REQUEST_CANCELLED,
    500: SERVICE_UNAVAILABLE,
    502: SERVICE_UNAVAILABLE,
    503: SERVICE_UNAVAILABLE,
    504: SERVICE_UNAVAILABLE,
    529: SERVICE_UNAVAILABLE,
}

# Maps SafeHTTPError.kind values to provider-independent SHL codes.
# String values avoid a dependency on the HTTP utility module.
HTTP_EXCEPTION_CODES = {
    "timeout": TIMEOUT,
    "transport": NETWORK_ERROR,
    "local_connection": LOCAL_CONNECTION_FAILED,
    "network": NETWORK_ERROR,
    "http_error": NETWORK_ERROR,
    "security": SECURITY_VIOLATION,
    "security_violation": SECURITY_VIOLATION,
    "response_too_large": RESPONSE_TOO_LARGE,
    "invalid_content_type": INVALID_CONTENT_TYPE,
    "invalid_response": INVALID_RESPONSE,
    "auth_blocked": AUTH_BLOCKED,
    "auth_expired": AUTH_EXPIRED,
    "api_not_found": API_NOT_FOUND,
    "lang_pair_unsupported": LANG_PAIR_UNSUPPORTED,
}

GENERIC_RESPONSE_CODES = {ACCESS_DENIED, INVALID_REQUEST, RATE_LIMIT_EXCEEDED}


class ErrorParser:
    """Provider-independent parser for translation service errors."""

    def __init__(
        self,
        provider: str,
        config: Mapping[str, Any] | None = None,
        *, clock=None,
    ) -> None:
        self._clock = time if clock is None else clock
        self.provider = provider
        self.config = dict(config or {})

        self.failure_conditions = tuple(
            self.config.get("failure_conditions", ())
        )

        self.code_paths = tuple(
            self.config.get("code_paths", ())
        )

        self.message_paths = tuple(
            self.config.get("message_paths", ())
        )

        self.error_code_map = dict(
            self.config.get("error_codes", {})
        )
        self.casefolded_error_codes = {
            code.casefold(): mapped
            for code, mapped in self.error_code_map.items()
            if isinstance(code, str)
        }
        self.embedded_status_paths = self.config.get("embedded_status_paths")
        self.marked_status_paths = self.config.get("marked_status_paths", ())
        self.prefer_numeric_subcodes = self.config.get("prefer_numeric_subcodes", False)
        self.status_messages = self.config.get("status_messages", {})

    def parse(
        self,
        response: Any = None,
        *,
        http_status: int | None = None,
        exception: Exception | None = None,
        retry_after_header: str | None = None,
        profile_status: int | None = None,
    ) -> NormalizedError | None:
        """
        Parse a provider response into a normalized SHL error.

        Returns None when the response is considered successful.
        """
        if exception is not None:
            return self._parse_exception(
                exception,
                http_status,
            )

        payload = self._decode_payload(response)

        if payload is None:
            # Empty bodies are valid for successful HTTP responses.
            if (
                response is None
                and http_status is not None
                and 200 <= http_status < 400
            ):
                return None

            if isinstance(response, bytes):
                response = response.decode("utf-8", errors="replace")
            return self._parse_invalid_response(
                http_status,
                message=response if isinstance(response, str) else None,
                retry_after=self._parse_retry_after(retry_after_header),
            )

        failure_condition = self._find_failure_condition(payload)
        provider_code, embedded_status = self._find_mapped_error_code(payload)
        if profile_status is not None:
            embedded_status = profile_status
        raw_code = self._find_error_code(payload)
        provider_error_code = provider_code or raw_code
        if (
            self.prefer_numeric_subcodes and raw_code and len(raw_code) == 4
            and raw_code.isascii() and raw_code.isdecimal()
        ):
            provider_error_code = raw_code
        message = self._find_message(payload)
        if (
            failure_condition is not None
            or provider_code is not None
            or embedded_status is not None
            or (http_status or 0) >= 400
        ):
            status = http_status
            if embedded_status is not None and (status or 0) < 400:
                status = embedded_status
            condition_code = (failure_condition or {}).get("code")
            if condition_code is not None:
                normalized_code = str(condition_code)
            else:
                normalized_code = self._normalize_error_code(provider_code, status, message)
            return self._build_error(
                normalized_code,
                message=message,
                http_status=status,
                provider_code=provider_error_code,
                details=payload,
                retry_after=self._parse_retry_after(retry_after_header),
                response_http_status=http_status if status != http_status else None,
            )

        if http_status is not None and 200 <= http_status < 400:
            return None

        return self._parse_invalid_response(
            http_status,
            payload=payload,
            retry_after=self._parse_retry_after(retry_after_header),
        )

    def _build_error(
        self,
        code: str,
        *,
        message: str | None,
        http_status: int | None,
        provider_code: str | None,
        details: Mapping[str, Any] | None,
        retry_after: float | None = None,
        response_http_status: int | None = None,
    ) -> NormalizedError:
        """Build a normalized SHL error."""
        safe_message = scrub_secret_text(message) if isinstance(message, str) else message
        safe_details = None
        if details is not None:
            try:
                redacted = redact_mapping(
                    dict(details),
                    redact_secrets_in_strings=True,
                    max_depth=6,
                    max_list=50,
                    max_str=2000,
                )
                safe_details = redacted if isinstance(redacted, dict) else {"value": redacted}
            except Exception:
                safe_details = {"redaction_error": "failed_to_redact_details"}
        return NormalizedError(
            code=code,
            provider=self.provider,
            message=safe_message,
            temporary=is_temporary_error(code),
            retryable=is_retryable_error(code),
            http_status=http_status,
            provider_code=provider_code,
            details=safe_details,
            retry_after=retry_after,
            response_http_status=response_http_status,
        )

    def _normalize_error_code(
        self,
        provider_code: str | None,
        status: int | None,
        message: str | None,
    ) -> str:
        """Use a specific provider code, then a status-specific message or status."""
        code = self._normalize_provider_code(provider_code) if provider_code is not None else UNKNOWN_ERROR
        if status == 402:
            return self._from_http_status_code(status)
        if code in {UNKNOWN_ERROR, INVALID_REQUEST}:
            normalized_message = (message or "").casefold()
            for fragment, message_code in self.status_messages.get(status, {}).items():
                if fragment in normalized_message:
                    return message_code
        if code == UNKNOWN_ERROR:
            return self._from_http_status_code(status)
        return code

    def _decode_payload(
        self,
        response: Any,
    ) -> dict[str, Any] | None:
        """Decode a response into a mapping."""
        if response is None:
            return None

        if isinstance(response, Mapping):
            return dict(response)

        if isinstance(response, bytes):
            response = response.decode("utf-8", errors="replace")

        if isinstance(response, str):
            if not response.strip():
                return None

            try:
                payload = json.loads(response)
            except (json.JSONDecodeError, ValueError):
                return None

            if isinstance(payload, Mapping):
                return dict(payload)

        return None

    def _find_failure_condition(
        self,
        payload: Mapping[str, Any],
    ) -> Mapping[str, Any] | None:
        """Return the first configured condition that indicates failure."""
        for condition in self.failure_conditions:
            if not isinstance(condition, Mapping):
                continue

            path = condition.get("path")
            operator = condition.get("operator", "eq")

            if not isinstance(path, Sequence) or isinstance(
                path,
                (str, bytes),
            ):
                continue

            value = self._get_path(payload, path)

            if self._condition_matches(
                value,
                operator,
                condition.get("value"),
            ):
                return condition

        return None

    @staticmethod
    def _condition_matches(
        value: Any,
        operator: str,
        expected: Any,
    ) -> bool:
        """Evaluate a declarative failure condition."""
        if operator == "exists":
            return value is not None

        if operator == "not_exists":
            return value is None

        if operator == "eq":
            return value == expected

        if operator == "ne":
            return value != expected

        if operator == "in":
            if isinstance(expected, (set, frozenset, tuple, list)):
                return value in expected
            return False

        if operator == "not_in":
            if isinstance(expected, (set, frozenset, tuple, list)):
                return value not in expected
            return False

        return False

    def _find_error_code(
        self,
        payload: Mapping[str, Any],
    ) -> str | None:
        """Find the first provider error code from configured paths."""
        value = self._find_value(payload, self.code_paths)

        if value is None:
            return None

        if isinstance(value, (str, int, float)):
            return str(value)

        return None

    def _find_mapped_error_code(
        self,
        payload: Mapping[str, Any],
    ) -> tuple[str | None, int | None]:
        """
        Prefer a specific provider code to a general code or numeric status.

        Keep a numeric status from the body as a fallback when the HTTP
        response itself indicates success.
        """
        specific_code = None
        generic_code = None
        mapped_numeric_code = None
        embedded_status = None
        for path in self.code_paths:
            value = self._get_path(payload, path)
            if not isinstance(value, (str, int)):
                continue

            numeric_code = self._coerce_code(value)
            if isinstance(numeric_code, int):
                if is_http_error_status(numeric_code) and self.embedded_status_paths is not None:
                    if embedded_status is None and path in self.embedded_status_paths:
                        embedded_status = numeric_code
                    continue
                if mapped_numeric_code is None and self._normalize_provider_code(value) != UNKNOWN_ERROR:
                    mapped_numeric_code = str(value)
                continue
            code = self._normalize_provider_code(value)
            if code in GENERIC_RESPONSE_CODES:
                generic_code = generic_code or str(value)
            elif code != UNKNOWN_ERROR:
                specific_code = specific_code or str(value)

        for marker_path, status_path in self.marked_status_paths:
            marker = self._get_path(payload, marker_path)
            if isinstance(marker, Mapping) or marker in ("error", "Error"):
                value = self._get_path(payload, status_path)
                if is_http_error_status(value):
                    embedded_status = int(value)
                    break
        if self.prefer_numeric_subcodes and mapped_numeric_code:
            return mapped_numeric_code, embedded_status
        return specific_code or generic_code or mapped_numeric_code, embedded_status

    def _find_message(
        self,
        payload: Mapping[str, Any],
    ) -> str | None:
        """Find an error message using configured paths."""
        value = self._find_value(payload, self.message_paths)

        if value is None:
            return None

        if isinstance(value, str):
            return value

        if isinstance(value, (int, float)):
            return str(value)

        if isinstance(value, (list, tuple)):
            return "; ".join(str(item) for item in value)

        if isinstance(value, Mapping):
            return json.dumps(value, ensure_ascii=False)

        return str(value)

    def _find_value(
        self,
        payload: Mapping[str, Any],
        paths: Sequence[Sequence[str]],
    ) -> Any:
        """Return the first value found from configured paths."""
        for path in paths:
            value = self._get_path(payload, path)

            if value is not None:
                return value

        return None

    @staticmethod
    def _get_path(
        payload: Mapping[str, Any],
        path: Sequence[str],
    ) -> Any:
        """Read a nested value from a mapping."""
        current: Any = payload

        for key in path:
            if not isinstance(current, Mapping):
                return None

            if key not in current:
                return None

            current = current[key]

        return current

    def _normalize_provider_code(
        self,
        provider_code: str | int,
    ) -> str:
        """Map a provider-specific code to an SHL error code."""
        provider_code_str = str(provider_code)

        normalized = self.error_code_map.get(provider_code_str)
        if normalized is None:
            normalized = self.casefolded_error_codes.get(provider_code_str.casefold())

        if normalized is not None:
            return normalized

        coerced = self._coerce_code(provider_code_str)

        try:
            normalized = self.error_code_map.get(coerced)
        except TypeError:
            normalized = None

        if normalized is not None:
            return normalized

        return UNKNOWN_ERROR

    @staticmethod
    def _coerce_code(value: Any) -> Any:
        """Convert numeric string codes to integers when possible."""
        try:
            return int(value)
        except (TypeError, ValueError):
            return value

    def _from_http_status_code(
        self,
        http_status: int | None,
    ) -> str:
        """
        Map an HTTP status using the provider configuration first.

        Provider error mappings may use integer or string keys.
        The generic HTTP mapping is only a fallback.
        """
        if http_status is None:
            return UNKNOWN_ERROR

        provider_code = self.error_code_map.get(http_status)

        if provider_code is None:
            provider_code = self.error_code_map.get(str(http_status))

        if provider_code is not None:
            return provider_code

        return DEFAULT_HTTP_CODES.get(
            http_status,
            UNKNOWN_ERROR,
        )

    def _parse_invalid_response(
        self,
        http_status: int | None,
        payload: Mapping[str, Any] | None = None,
        *,
        message: str | None = None,
        retry_after: float | None = None,
    ) -> NormalizedError:
        """Create an error for an invalid or undecodable response."""
        if http_status is not None and http_status >= 400:
            code = self._normalize_error_code(None, http_status, message)

            if code == UNKNOWN_ERROR:
                code = INVALID_RESPONSE
        else:
            code = INVALID_RESPONSE

        return self._build_error(
            code,
            message=message or "Invalid or empty provider response.",
            http_status=http_status,
            provider_code=None,
            details={"response": message} if message else payload,
            retry_after=retry_after,
        )

    def _parse_exception(
        self,
        exception: Exception,
        http_status: int | None,
    ) -> NormalizedError:
        """Normalize an exception into an SHL error."""
        kind = getattr(exception, "kind", None)
        exception_status = getattr(exception, "status_code", None)
        response_body = getattr(exception, "response_body", None)

        if isinstance(exception, urllib.error.HTTPError):
            http_status = exception.code

            try:
                response_body = exception.read()
            except (OSError, ValueError):
                response_body = None

            return self._parse_http_exception(
                exception,
                http_status,
                response_body,
            )

        if http_status is None and isinstance(exception_status, int):
            http_status = exception_status

        if kind == "http_status":
            return self._parse_http_exception(
                exception,
                http_status,
                response_body,
            )

        if isinstance(kind, str) and kind in HTTP_EXCEPTION_CODES:
            code = HTTP_EXCEPTION_CODES[kind]

            return self._build_error(
                code,
                message=str(exception) or None,
                http_status=http_status,
                provider_code=None,
                retry_after=self._parse_retry_after(getattr(exception, "retry_after_header", None)),
                details={
                    "exception_type": type(exception).__name__,
                    "kind": kind,
                },
            )

        code = self._exception_to_code(exception)

        if (
            http_status is not None
            and http_status >= 400
            and code == UNKNOWN_ERROR
        ):
            code = self._from_http_status_code(http_status)

        return self._build_error(
            code,
            message=str(exception) or None,
            http_status=http_status,
            provider_code=None,
            details={
                "exception_type": type(exception).__name__,
                "exception_message": str(exception),
            },
        )

    def _parse_http_exception(
        self,
        exception: Exception,
        http_status: int | None,
        response_body: Any,
    ) -> NormalizedError:
        """
        Parse an HTTP exception using the provider's response and
        HTTP status mappings while preserving diagnostic details.
        """
        retry_after_header = getattr(exception, "retry_after_header", None)
        if isinstance(exception, urllib.error.HTTPError) and exception.headers is not None:
            retry_after_header = exception.headers.get("Retry-After")
        retry_after = self._parse_retry_after(retry_after_header)
        payload = self._decode_payload(response_body)

        if payload is not None:
            parsed_error = self.parse(
                payload,
                http_status=http_status,
            )

            if parsed_error is not None:
                return self._build_error(
                    parsed_error.code,
                    message=(
                        parsed_error.message
                        or str(exception)
                        or None
                    ),
                    http_status=(
                        parsed_error.http_status
                        if parsed_error.http_status is not None
                        else http_status
                    ),
                    provider_code=parsed_error.provider_code,
                    retry_after=retry_after,
                    response_http_status=parsed_error.response_http_status,
                    details={
                        "response": payload,
                        "exception_type": type(exception).__name__,
                        "exception_message": str(exception),
                        "kind": "http_status",
                    },
                )

        if isinstance(response_body, bytes):
            body_message = response_body.decode("utf-8", errors="replace")
        else:
            body_message = response_body if isinstance(response_body, str) else None
        code = self._normalize_error_code(None, http_status, body_message)

        if code == UNKNOWN_ERROR:
            code = INVALID_RESPONSE

        return self._build_error(
            code,
            message=body_message or str(exception) or None,
            http_status=http_status,
            provider_code=None,
            retry_after=retry_after,
            details={
                "response": response_body,
                "exception_type": type(exception).__name__,
                "exception_message": str(exception),
                "kind": "http_status",
            },
        )

    def _parse_retry_after(self, value: str | None) -> float | None:
        return parse_retry_after(value, self._clock.time())

    @staticmethod
    def _exception_to_code(exception: Exception) -> str:
        """Map common Python exceptions to SHL error codes."""
        if isinstance(exception, (TimeoutError, socket.timeout)):
            return TIMEOUT

        if isinstance(exception, ssl.SSLError):
            return NETWORK_ERROR

        if isinstance(exception, urllib.error.URLError):
            reason = exception.reason

            if isinstance(reason, (TimeoutError, socket.timeout)):
                return TIMEOUT

            if isinstance(reason, ssl.SSLError):
                return NETWORK_ERROR

            return NETWORK_ERROR

        if isinstance(exception, ConnectionError):
            return NETWORK_ERROR

        name = type(exception).__name__.lower()
        message = str(exception).lower()
        combined = f"{name} {message}"

        if "security_violation" in combined:
            return SECURITY_VIOLATION

        if "response_too_large" in combined:
            return RESPONSE_TOO_LARGE

        if "invalid_content_type" in combined:
            return INVALID_CONTENT_TYPE

        if "api_not_found" in combined:
            return API_NOT_FOUND

        if "lang_pair_unsupported" in combined:
            return LANG_PAIR_UNSUPPORTED

        if (
            "auth_blocked" in combined
            or "account blocked" in combined
        ):
            return AUTH_BLOCKED

        if (
            "auth_expired" in combined
            or "token expired" in combined
            or "credential expired" in combined
        ):
            return AUTH_EXPIRED

        if "timeout" in combined or "timed out" in combined:
            return TIMEOUT

        if "connection" in name or "connect" in name:
            return NETWORK_ERROR

        if "auth" in name or "authentication" in combined:
            return AUTH_FAILED

        if "access denied" in combined or "permission" in name:
            return ACCESS_DENIED

        if "rate" in combined and "limit" in combined:
            return RATE_LIMIT_EXCEEDED

        if "quota" in combined:
            return QUOTA_EXCEEDED

        if "text" in combined and "long" in combined:
            return TEXT_TOO_LONG

        if "request" in combined and "long" in combined:
            return REQUEST_TOO_LONG

        if "method" in combined and "allowed" in combined:
            return METHOD_NOT_ALLOWED

        if "already" in combined and "exist" in combined:
            return ALREADY_EXISTS

        if (
            "language pair" in combined
            and (
                "unsupported" in combined
                or "not supported" in combined
            )
        ):
            return LANG_PAIR_UNSUPPORTED

        if "api" in combined and "not found" in combined:
            return API_NOT_FOUND

        if "language" in combined and (
            "unsupported" in combined
            or "not supported" in combined
        ):
            return LANG_UNSUPPORTED

        if "not found" in combined:
            return NOT_FOUND

        return UNKNOWN_ERROR


def is_temporary_error(code: str) -> bool:
    """Return whether an error is considered temporary."""
    return code in {
        RATE_LIMIT_EXCEEDED,
        CONCURRENCY_LIMIT_EXCEEDED,
        DAILY_LIMIT_EXCEEDED,
        NETWORK_ERROR,
        LOCAL_CONNECTION_FAILED,
        SERVICE_UNAVAILABLE,
        ENDPOINT_UNAVAILABLE,
        TIMEOUT,
        REQUEST_CANCELLED,
    }

def is_retryable_error(code: str) -> bool:
    """Return whether an error can normally be retried."""
    return code in {
        RATE_LIMIT_EXCEEDED,
        CONCURRENCY_LIMIT_EXCEEDED,
        NETWORK_ERROR,
        LOCAL_CONNECTION_FAILED,
        SERVICE_UNAVAILABLE,
        ENDPOINT_UNAVAILABLE,
        TIMEOUT,
        REQUEST_CANCELLED,
    }
