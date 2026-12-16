"""
Shared constants, exceptions, and helpers for safe HTTP utilities.

Adapted for forgepath. Original implementation by Tuomas Lähteenmäki (MIT).
Provides a common SafeHTTPError and helpers used by outbound (safe_http.py)
and local/internal (safe_local_http.py) request paths.
"""
from __future__ import annotations

import http.client
import ipaddress
import json
import re
import socket
import ssl
from collections.abc import Mapping
from dataclasses import dataclass, field
from email.message import Message
from typing import Protocol

from forgepath._version import __version__
from forgepath.core.rate_limits import extract_rate_limit_headers
from forgepath.core.redaction import scrub_secret_text


@dataclass(frozen=True)
class JSONPostResponse:
    data: dict
    http_status: int = 200
    retry_after_header: str | None = None
    rate_limit_headers: dict[str, str] = field(default_factory=dict)
    error_code_header: str | None = field(default=None, repr=False)


class SafeHTTPError(Exception):
    """An HTTP, transport, or security failure.

    `forgepath.core.errors.parser.HTTP_EXCEPTION_CODES` defines how
    `kind` values are normalized. The parser handles `http_status`
    separately using the HTTP status and provider response body.

    HTTP status, response body, and Retry-After are optional diagnostics.
    """

    def __init__(
        self,
        message: str,
        *,
        kind: str = "http_error",
        status_code: int | None = None,
        response_body: str | None = None,
        retry_after_header: str | None = None,
        rate_limit_headers: dict[str, str] | None = None,
        error_code_header: str | None = None,
    ) -> None:
        safe_message = scrub_secret_text(str(message)) if message else str(message)
        super().__init__(safe_message)
        self.kind = kind
        self.request_unsent = False
        self.status_code = status_code
        self.response_body = response_body
        self.retry_after_header = retry_after_header
        self.rate_limit_headers = rate_limit_headers or {}
        self.error_code_header = error_code_header

    def __repr__(self) -> str:
        body_len = len(self.response_body) if isinstance(self.response_body, str) else 0
        return f"{type(self).__name__}(kind={self.kind!r}, status_code={self.status_code!r}, response_body_len={body_len})"


# Shared limits — both paths use the same values.
MAX_RESPONSE_BYTES = 65536  # 64 KB
MAX_REDIRECTS = 3
DEFAULT_TIMEOUT = 10.0
_MAX_ERROR_BODY_CHARS = 2048

SHL_USER_AGENT = f"forgepath/{__version__}"


class _ReadableResponse(Protocol):
    """Anything with a bytes-returning read() method.

    Covers both http.client.HTTPResponse and urllib.error.HTTPError,
    which do not share a common base class for reading.
    """

    def read(self, amt: int = ...) -> bytes: ...


ERROR_CODE_HEADER = "X-Error-Code"


def extract_error_code_header(headers: Mapping[str, str] | Message | None) -> str | None:
    """Keep only an unambiguous, bounded X-Error-Code value."""
    if headers is None:
        return None
    values = [value.strip() for name, value in headers.items() if name.lower() == ERROR_CODE_HEADER.lower()]
    if len(values) == 1 and re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", values[0]):
        return values[0]
    return None


def extract_retry_after(headers: Mapping[str, str] | Message | None) -> str | None:
    """Return the first Retry-After header value, regardless of casing."""
    if headers is not None:
        for name, value in headers.items():
            if name.casefold() == "retry-after":
                return value
    return None


def resolve_all_ips(
    hostname: str,
    port: int = 443,
) -> list[ipaddress.IPv4Address | ipaddress.IPv6Address]:
    """Resolve hostname to all IPs via getaddrinfo.

    Returns an empty list on any failure (fail-closed). Both the outbound
    and local paths use this so their DNS behavior stays identical.
    """
    try:
        infos = socket.getaddrinfo(
            hostname,
            port,
            proto=socket.IPPROTO_TCP,
        )
    except (OSError, UnicodeError):
        return []

    if not infos:
        return []

    ips: list[ipaddress.IPv4Address | ipaddress.IPv6Address] = []

    for info in infos:
        try:
            ips.append(ipaddress.ip_address(info[4][0]))
        except (ValueError, IndexError, TypeError):
            # Malformed getaddrinfo answer — treat as failure (fail-closed).
            return []

    return ips


def read_limited_response(
    response: _ReadableResponse,
    max_bytes: int = MAX_RESPONSE_BYTES,
) -> bytes:
    """Read a response body without exceeding the configured size limit.

    Reads one byte past the limit so overflow is detected cleanly instead
    of silently truncating the middle of a JSON payload.
    """
    try:
        raw = response.read(max_bytes + 1)
    except ssl.SSLError as exc:
        raise SafeHTTPError(f"TLS error reading HTTP response: {exc}", kind="security") from exc
    except http.client.IncompleteRead as exc:
        raise SafeHTTPError(f"Incomplete HTTP response: {exc}", kind="invalid_response") from exc
    except OSError as exc:
        kind = "timeout" if isinstance(exc, TimeoutError) else "transport"
        raise SafeHTTPError(
            f"Failed to read HTTP response: {exc}",
            kind=kind,
        ) from exc

    if len(raw) > max_bytes:
        raise SafeHTTPError(
            f"Response exceeds {max_bytes} byte limit.",
            kind="response_too_large",
        )

    return raw


def http_status_error(
    response: _ReadableResponse,
    status_code: int,
    retry_after_header: str | None,
    rate_limit_headers: dict[str, str] | None = None,
    *,
    error_code_header: str | None = None,
) -> SafeHTTPError:
    """Capture a bounded error body or propagate a more specific read failure."""
    try:
        raw = read_limited_response(response)
    except SafeHTTPError as exc:
        raise SafeHTTPError(
            str(exc),
            kind=exc.kind,
            status_code=status_code,
            retry_after_header=retry_after_header,
            rate_limit_headers=rate_limit_headers,
        ) from exc

    body = raw.decode("utf-8", errors="replace")
    if len(body) > _MAX_ERROR_BODY_CHARS:
        body = body[:_MAX_ERROR_BODY_CHARS] + "... (truncated)"
    return SafeHTTPError(
        f"API returned HTTP status {status_code}.",
        kind="http_status",
        status_code=status_code,
        response_body=body or None,
        retry_after_header=retry_after_header,
        rate_limit_headers=rate_limit_headers,
        error_code_header=error_code_header,
    )


def read_json_post_response(response: http.client.HTTPResponse) -> JSONPostResponse:
    status = response.status
    retry_after = extract_retry_after(response.headers)
    quota_headers = extract_rate_limit_headers(response.headers)
    error_code_header = extract_error_code_header(response.headers)
    if status != 200:
        raise http_status_error(
            response, status, retry_after, quota_headers, error_code_header=error_code_header,
        )

    diagnostics = {
        "status_code": status,
        "retry_after_header": retry_after,
        "rate_limit_headers": quota_headers,
    }
    content_type = (response.headers.get("Content-Type") or "").lower()
    if not content_type.startswith("application/json"):
        raise SafeHTTPError(
            f"Unexpected Content-Type: {content_type!r}",
            kind="invalid_content_type",
            **diagnostics,
        )
    try:
        raw = read_limited_response(response)
    except SafeHTTPError as exc:
        raise SafeHTTPError(str(exc), kind=exc.kind, **diagnostics) from exc
    try:
        data = json.loads(raw.decode("utf-8"))
    except ValueError as exc:
        raise SafeHTTPError(
            f"Failed to decode JSON response: {exc}", kind="invalid_response", **diagnostics,
        ) from exc
    if not isinstance(data, dict):
        raise SafeHTTPError(
            "Invalid API response format: expected a JSON object.",
            kind="invalid_response",
            **diagnostics,
        )
    return JSONPostResponse(data, status, retry_after, quota_headers, error_code_header)

