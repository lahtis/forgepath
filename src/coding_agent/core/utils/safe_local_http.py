"""
Safe, dependency-free HTTP helpers for local/internal endpoints.

Adapted for coding-agent from utilities by Tuomas Lähteenmäki (MIT).

Security model:
- Local/internal path only (explicit host and port allowlists)
- http and https allowed
- Non-global DNS resolution required for non-loopback allowlisted names
- Redirects are NOT followed
- Response size limit, timeout, and Content-Type check
"""

import http.client
import json
import ssl
import urllib.error
import urllib.request
import warnings
from ipaddress import ip_address
from typing import Iterable, NoReturn, TypedDict, cast
from urllib.parse import urlsplit

from .safe_http_common import (
    DEFAULT_TIMEOUT,
    JSONPostResponse,
    MAX_RESPONSE_BYTES,
    SHL_USER_AGENT,
    SafeHTTPError,
    extract_retry_after,
    http_status_error,
    read_limited_response,
    resolve_all_ips,
)


DEFAULT_ALLOWED_LOCAL_HOSTS = {
    "localhost",
    "127.0.0.1",
    "::1",
    "ollama.internal",
    "libretranslate.internal",
}

DEFAULT_ALLOWED_LOCAL_PORTS = {80, 443, 8000, 8080, 11434, 5000}

# Numeric loopback addresses do not require DNS resolution.
_LOOPBACK_LITERALS = {"127.0.0.1", "::1"}


def _normalize_allowed_hosts(allowed_hosts: Iterable[str] | None) -> set[str]:
    src = DEFAULT_ALLOWED_LOCAL_HOSTS if allowed_hosts is None else allowed_hosts
    return {str(h).lower() for h in src}


def _normalize_allowed_ports(allowed_ports: Iterable[int] | None) -> set[int]:
    src = DEFAULT_ALLOWED_LOCAL_PORTS if allowed_ports is None else allowed_ports
    return {int(p) for p in src}

def _resolve_safe(
    hostname: str,
    port: int,
) -> str | None:
    """Return one approved internal IP, or None if resolution is unsafe.

    Fail-closed. For localhost, every resolved address must be a loopback
    address. For other allowlisted names, global IPs are rejected.
    """
    ips = resolve_all_ips(hostname, port)

    if not ips:
        return None

    if hostname == "localhost":
        if not all(ip.is_loopback for ip in ips):
            return None
    elif any(ip.is_global for ip in ips):
        return None

    return str(ips[0])


def is_allowed_local_url(
    url: str,
    *,
    allowed_hosts: Iterable[str] | None = None,
    allowed_ports: Iterable[int] | None = None,
) -> bool:
    """Return True if URL targets an allowlisted local/internal host."""
    if not isinstance(url, str) or "\\" in url:
        return False

    try:
        parsed = urlsplit(url)
        port = parsed.port
    except (ValueError, TypeError):
        return False

    if parsed.scheme.lower() not in ("http", "https"):
        return False

    if parsed.username is not None or parsed.password is not None:
        return False

    hostname = (parsed.hostname or "").lower()
    hosts = _normalize_allowed_hosts(allowed_hosts)
    ports = _normalize_allowed_ports(allowed_ports)

    if hostname not in hosts:
        return False

    port = port or (443 if parsed.scheme.lower() == "https" else 80)

    if port not in ports:
        return False

    if hostname not in _LOOPBACK_LITERALS:
        if _resolve_safe(hostname, port) is None:
            return False

    return True


class ModelLocalHTTPOptions(TypedDict):
    allowed_hosts: set[str]
    allowed_ports: set[int]


def model_local_http_options(
    url: str,
    lan_allowlist: Iterable[str] = (),
    allowed_local_ports: Iterable[int] | None = None,
) -> ModelLocalHTTPOptions:
    """Return local HTTP options for a configured model endpoint."""
    hosts = set(DEFAULT_ALLOWED_LOCAL_HOSTS)
    ports = set(allowed_local_ports or DEFAULT_ALLOWED_LOCAL_PORTS)
    try:
        parsed = urlsplit(url)
        host = (parsed.hostname or "").lower()
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
    except ValueError:
        return {"allowed_hosts": hosts, "allowed_ports": ports}
    try:
        is_listed_lan = str(ip_address(host)) in lan_allowlist
    except ValueError:
        is_listed_lan = False
    if is_listed_lan:
        hosts.add(host)
    if is_listed_lan or host in {"localhost", *_LOOPBACK_LITERALS}:
        ports.add(port)
    return {"allowed_hosts": hosts, "allowed_ports": ports}


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Refuse to follow redirects on the local path."""

    def redirect_request(self, req, fp, code, msg, hdrs, newurl):
        raise SafeHTTPError(
            "Redirects are not followed on the local path.",
            kind="security",
            status_code=code,
        )


_SSL_CONTEXT = ssl.create_default_context()

# Internal services often use self-signed certificates. Verification stays
# enabled by default. Disable it only if a trusted deployment requires it.

_opener = urllib.request.build_opener(
    urllib.request.HTTPSHandler(context=_SSL_CONTEXT),
    _NoRedirectHandler(),
)


_direct_opener = urllib.request.build_opener(
    urllib.request.ProxyHandler({}),
    urllib.request.HTTPSHandler(context=_SSL_CONTEXT),
    _NoRedirectHandler(),
)


def _raise_http_error(error: urllib.error.HTTPError) -> NoReturn:
    """Convert HTTPError while preserving status and response body."""
    raise http_status_error(error, error.code, extract_retry_after(error.headers)) from error


def _network_error(error: BaseException) -> SafeHTTPError:
    """Convert a network exception into an SHL HTTP error."""
    if isinstance(error, TimeoutError):
        return SafeHTTPError(
            f"Local HTTP request timed out: {error}",
            kind="timeout",
        )

    if isinstance(error, urllib.error.URLError):
        reason = error.reason

        if isinstance(reason, TimeoutError):
            return SafeHTTPError(
                f"Local HTTP request timed out: {reason}",
                kind="timeout",
            )

    return SafeHTTPError(
        f"Local HTTP transport failure: {error}",
        kind="transport",
    )


# ---------------------------------------------------------------------------
# Public API — mirrors safe_http.py
# ---------------------------------------------------------------------------

def safe_local_urlopen(
    request: str | urllib.request.Request,
    timeout: float = DEFAULT_TIMEOUT,
    *,
    allowed_hosts: Iterable[str] | None = None,
    allowed_ports: Iterable[int] | None = None,
) -> http.client.HTTPResponse:
    """Open a request to an approved local/internal endpoint safely.

    Accepts a URL string or urllib.request.Request, preserving the
    request method, body, and headers. The URL is validated against
    the allowlist before the connection is attempted.

    Raises SafeHTTPError for URL validation, HTTP, transport, timeout,
    and redirect failures.
    """
    if isinstance(request, str):
        url = request
    elif isinstance(request, urllib.request.Request):
        url = request.full_url
    else:
        raise TypeError(
            "request must be a URL string or urllib.request.Request"
        )

    if not is_allowed_local_url(
        url, allowed_hosts=allowed_hosts, allowed_ports=allowed_ports
    ):
        raise SafeHTTPError(
            "Insecure or forbidden local URL requested.",
            kind="security",
        )

    try:
        host = (urlsplit(url).hostname or "").lower()
        opener = _opener if host in DEFAULT_ALLOWED_LOCAL_HOSTS else _direct_opener
        response = opener.open(request, timeout=timeout)
    except urllib.error.HTTPError as exc:
        _raise_http_error(exc)
    except urllib.error.URLError as exc:
        raise _network_error(exc) from exc
    except OSError as exc:
        raise _network_error(exc) from exc

    return cast(http.client.HTTPResponse, response)


def safe_local_http_post(
    url: str,
    json_data: dict,
    timeout: float = DEFAULT_TIMEOUT,
    headers: dict[str, str] | None = None,
    *,
    allowed_hosts: Iterable[str] | None = None,
    allowed_ports: Iterable[int] | None = None,
) -> dict:
    """Deprecated: use safe_local_http_post_response for response metadata."""
    warnings.warn(
        "safe_local_http_post is deprecated. Use safe_local_http_post_response.",
        DeprecationWarning,
        stacklevel=2,
    )
    return safe_local_http_post_response(
        url, json_data, timeout=timeout, headers=headers,
        allowed_hosts=allowed_hosts, allowed_ports=allowed_ports,
    ).data


def safe_local_http_post_response(
    url: str,
    json_data: dict,
    timeout: float = DEFAULT_TIMEOUT,
    headers: dict[str, str] | None = None,
    *,
    allowed_hosts: Iterable[str] | None = None,
    allowed_ports: Iterable[int] | None = None,
) -> JSONPostResponse:
    """POST JSON to an approved local/internal endpoint.

    Returns the decoded JSON object and response metadata.
    Only HTTP 200 responses with a JSON object are accepted.
    Extra headers (e.g. Authorization) can be provided and will override defaults.
    """
    if not is_allowed_local_url(
        url, allowed_hosts=allowed_hosts, allowed_ports=allowed_ports
    ):
        raise SafeHTTPError(
            "Insecure or forbidden local URL requested.",
            kind="security",
        )

    try:
        data_bytes = json.dumps(
            json_data,
            ensure_ascii=False,
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise SafeHTTPError(
            f"Could not encode request JSON: {exc}",
            kind="invalid_response",
        ) from exc

    req_headers = {
        "Content-Type": "application/json; charset=utf-8",
        "User-Agent": SHL_USER_AGENT,
    }
    if headers:
        req_headers.update(headers)

    req = urllib.request.Request(
        url,
        data=data_bytes,
        headers=req_headers,
        method="POST",
    )

    try:
        with safe_local_urlopen(
            req,
            timeout=timeout,
            allowed_hosts=allowed_hosts,
            allowed_ports=allowed_ports,
        ) as response:
            status = response.status
            retry_after_header = extract_retry_after(response.headers)

            if status != 200:
                raise http_status_error(response, status, retry_after_header)

            content_type = (
                response.headers.get("Content-Type") or ""
            ).lower()

            if not content_type.startswith("application/json"):
                raise SafeHTTPError(
                    f"Unexpected Content-Type: {content_type!r}",
                    kind="invalid_content_type",
                    status_code=status,
                )

            raw = read_limited_response(
                response,
                MAX_RESPONSE_BYTES,
            )

    except urllib.error.HTTPError as exc:
        _raise_http_error(exc)
    except urllib.error.URLError as exc:
        raise _network_error(exc) from exc
    except OSError as exc:
        raise _network_error(exc) from exc

    try:
        parsed_response = json.loads(raw.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise SafeHTTPError(
            f"Failed to decode JSON response: {exc}",
            kind="invalid_response",
            status_code=200,
        ) from exc

    if not isinstance(parsed_response, dict):
        raise SafeHTTPError(
            "Invalid API response format: expected a JSON object.",
            kind="invalid_response",
            status_code=200,
        )

    return JSONPostResponse(parsed_response, status, retry_after_header)

