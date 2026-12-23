from __future__ import annotations

import io
import json
import time
import urllib.error
from dataclasses import dataclass, field
from email.message import Message
from typing import TYPE_CHECKING, Any

from forgepath.core.errors import OPENAI_COMPATIBLE, ErrorParser, NormalizedError
from forgepath.core.errors.parser import is_http_error_status
from forgepath.core.errors.providers import MISTRAL, is_ollama_endpoint, provider_error_config
from forgepath.core.utils import (
    SafeHTTPError,
    is_allowed_local_url,
    is_safe_url,
)
from forgepath.core.utils.safe_http import safe_http_post_response
from forgepath.core.utils.safe_http_common import (
    ERROR_CODE_HEADER,
    JSONPostResponse,
    extract_error_code_header,
)
from forgepath.core.utils.safe_local_http import (
    model_local_http_options,
    safe_local_http_post_response,
)

if TYPE_CHECKING:
    from forgepath.core.provider_error_policy import ProviderErrorPolicy


@dataclass
class ProviderEndpoint:
    name: str
    base_url: str
    model: str
    api_key_env: str = ""
    api_key_optional: bool = False
    timeout: int = 120
    max_ctx: int = 4096
    supports_tools: bool = False
    supports_json_mode: bool | None = None
    tier: str = "paid"  # local | free | paid
    cost_in: float = 0.0
    cost_out: float = 0.0
    lan_allowlist: tuple[str, ...] = ()
    provider_type: str = ""
    extra_body: dict[str, Any] = field(default_factory=dict)
    num_ctx: int | None = None
    error_policy: ProviderErrorPolicy | None = field(default=None, repr=False)
    configured_model: str = ""  # original configured model; `model` may be a dynamic candidate
    api_version: str = ""
    deployment_id: str = ""

    def __post_init__(self) -> None:
        if not self.configured_model:
            self.configured_model = self.model

    @property
    def is_ollama(self) -> bool:
        return is_ollama_endpoint(self.name, self.base_url, provider_type=self.provider_type)


@dataclass
class CompletionResult:
    content: str
    usage: dict | None = None
    raw: dict | None = None
    finish_reason: str | None = None
    http_status: int | None = None
    rate_limit_headers: dict[str, str] = field(default_factory=dict)
    ttft_ms: float | None = None
    response_model: str | None = None
    system_fingerprint: str | None = None


class ProviderResponseError(Exception):
    """A provider reported a JSON error in an HTTP 200 response."""

    def __init__(self, normalized: NormalizedError, response: JSONPostResponse | None = None) -> None:
        super().__init__(normalized.message or normalized.code)
        self.normalized = normalized
        self.status_code = response.http_status if response is not None else None
        self.rate_limit_headers = response.rate_limit_headers if response is not None else {}
        self.error_code_header = response.error_code_header if response is not None else None


class ProviderCancelledError(RuntimeError):
    """Raised when a streaming/provider request was cancelled by the user."""


def _as_http_error(exc: SafeHTTPError) -> urllib.error.HTTPError | None:
    """Carry HTTP status, bounded body, and quota headers to the router."""
    if exc.status_code is None or (exc.kind != "http_status" and exc.status_code != 429):
        return None
    body = (exc.response_body or "").encode("utf-8", errors="replace")
    headers = Message()
    for name, value in exc.rate_limit_headers.items():
        headers[name] = value
    if exc.error_code_header is not None:
        headers[ERROR_CODE_HEADER] = exc.error_code_header
    if exc.retry_after_header is not None and "Retry-After" not in headers:
        headers["Retry-After"] = exc.retry_after_header
    return urllib.error.HTTPError(
        url="",
        code=exc.status_code,
        msg=str(exc),
        hdrs=headers,
        fp=io.BytesIO(body),
    )


def _post_json_via_safe_utils(
    url: str,
    payload: dict,
    *,
    api_key: str,
    timeout: int,
    allowed_local_ports: set[int] | None = None,
    lan_allowlist: tuple[str, ...] = (),
) -> JSONPostResponse:
    headers = {"Authorization": f"Bearer {api_key}"}

    local_options = model_local_http_options(url, lan_allowlist, allowed_local_ports)
    if is_allowed_local_url(url, **local_options):
        return safe_local_http_post_response(
            url, payload, timeout=timeout, headers=headers, **local_options
        )

    # Ulkoiset/public endpointit (HTTPS + julkinen IP)
    if is_safe_url(url):
        return safe_http_post_response(url, payload, timeout=timeout, headers=headers)

    raise ValueError(
        f"Endpoint-URL ei ole sallittu turvallisille HTTP-kutsuille: {url} "
        "(expected an allowed local endpoint or a public HTTPS endpoint)"
    )


def _iter_sse_events(resp, cancel_event=None):
    if cancel_event is not None:
        try:
            sock = resp.fp.raw._sock  # type: ignore[attr-defined]
            sock.settimeout(0.5)
        except Exception:
            sock = None
    else:
        sock = None
    line_iter = None if hasattr(resp, "readline") else iter(resp)
    while True:
        if cancel_event is not None and getattr(cancel_event, "is_set", lambda: False)():
            raise ProviderCancelledError("Cancelled")
        try:
            if line_iter is not None:
                try:
                    raw = next(line_iter)
                except StopIteration:
                    return
            else:
                raw = resp.readline()
        except (TimeoutError, OSError) as e:
            if cancel_event is not None and getattr(cancel_event, "is_set", lambda: False)():
                raise ProviderCancelledError("Cancelled") from e
            if sock is not None:
                # Poll timeout while waiting for next SSE event.
                continue
            raise
        if not raw:
            return
        try:
            line = raw.decode("utf-8", errors="replace").strip()
        except Exception:
            continue
        if not line or line.startswith(":"):
            continue
        if line.startswith("data:"):
            line = line[5:].strip()
        if not line or line == "[DONE]":
            if line == "[DONE]":
                return
            continue
        try:
            yield json.loads(line)
        except Exception:
            continue


def _post_sse_via_safe_utils(
    url: str,
    payload: dict,
    *,
    api_key: str,
    timeout: int,
    allowed_local_ports: set[int] | None = None,
    lan_allowlist: tuple[str, ...] = (),
    cancel_event=None,
):
    """Best-effort SSE POST. Falls back by raising ValueError for unsupported local configs."""
    headers = {"Authorization": f"Bearer {api_key}", "Accept": "text/event-stream", "Content-Type": "application/json"}
    data = json.dumps(payload).encode("utf-8")

    local_options = model_local_http_options(url, lan_allowlist, allowed_local_ports)
    if is_allowed_local_url(url, **local_options):
        # Reuse local safe HTTP by doing a manual request through urllib with URL already validated.
        req = urllib.request.Request(url, data=data, headers=headers, method="POST")
        ctx = None
        try:
            import ssl as _ssl
            ctx = _ssl.create_default_context()
            # local endpoints may be http or https; for https local we use default context.
        except Exception:
            ctx = None
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:  # noqa: S310 - URL prevalidated by is_allowed_local_url
            rate_headers = {}
            try:
                from forgepath.core.utils.safe_http_common import (
                    extract_rate_limit_headers as _erlh,
                )
                rate_headers = _erlh(resp.headers) if hasattr(resp, "headers") else {}
            except Exception:
                rate_headers = {}
            yield {
                "__rate_limit_headers__": rate_headers,
                "__http_status__": getattr(resp, "status", 200),
                "__error_code_header__": extract_error_code_header(getattr(resp, "headers", None)),
            }
            for event in _iter_sse_events(resp, cancel_event=cancel_event):
                yield event
        return

    if is_safe_url(url):
        # Use stdlib opener path with redirects blocked; URL already validated as safe HTTPS.
        class _NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, req, fp, code, msg, hdrs, newurl):
                raise SafeHTTPError("Redirect blocked for streaming request.", kind="security", status_code=code)
        req = urllib.request.Request(url, data=data, headers=headers, method="POST")
        import ssl as _ssl
        ctx = _ssl.create_default_context()
        opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=ctx), _NoRedirect())
        with opener.open(req, timeout=timeout) as resp:
            rate_headers = {}
            try:
                from forgepath.core.utils.safe_http_common import extract_rate_limit_headers as _erl
                rate_headers = _erl(resp.headers)
            except Exception:
                rate_headers = {}
            yield {
                "__rate_limit_headers__": rate_headers,
                "__http_status__": getattr(resp, "status", 200),
                "__error_code_header__": extract_error_code_header(getattr(resp, "headers", None)),
            }
            for event in _iter_sse_events(resp, cancel_event=cancel_event):
                yield event
        return

    raise ValueError(
        f"Endpoint-URL ei ole sallittu turvallisille HTTP-kutsuille: {url} "
        "(expected an allowed local endpoint or a public HTTPS endpoint)"
    )


def _build_messages(system_prompt: str | None, user_prompt: str | None, messages: list[dict] | None) -> list[dict]:
    if messages is not None:
        return messages
    if system_prompt is None or user_prompt is None:
        raise ValueError("Either messages or both system_prompt and user_prompt must be provided")
    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]


def _ollama_chat_payload(payload: dict[str, Any], num_ctx: int) -> dict[str, Any]:
    request = payload.copy()
    options = dict(request.pop("options", {}))
    for key in ("temperature", "top_p", "seed", "stop", "frequency_penalty", "presence_penalty"):
        if key in request:
            options[key] = request.pop(key)
    max_tokens = request.pop("max_completion_tokens", request.pop("max_tokens", None))
    if max_tokens is not None:
        options["num_predict"] = max_tokens
    options["num_ctx"] = num_ctx
    request["options"] = options

    response_format = request.pop("response_format", None)
    if "format" not in request and isinstance(response_format, dict):
        if response_format.get("type") == "json_object":
            request["format"] = "json"
        elif response_format.get("type") == "json_schema":
            request["format"] = response_format["json_schema"]["schema"]
    return request


def _ollama_chat_response(data: dict[str, Any]) -> dict[str, Any]:
    if data.get("error") is not None or not isinstance(data.get("message"), dict):
        return data
    return {
        **data,
        "choices": [{"message": data["message"], "finish_reason": data.get("done_reason")}],
        "usage": {
            "prompt_tokens": data.get("prompt_eval_count"),
            "completion_tokens": data.get("eval_count"),
        },
    }


def post_chat_completion_result(
    ep: ProviderEndpoint,
    api_key: str,
    system_prompt: str | None = None,
    user_prompt: str | None = None,
    temperature: float = 0.1,
    retries: int = 0,
    backoff_seconds: float = 1.0,
    messages: list[dict] | None = None,
    stream: bool = False,
    on_text_delta: Any = None,
    cancel_event=None,
) -> CompletionResult:
    url = f"{ep.base_url.rstrip('/')}/chat/completions"
    is_mistral = provider_error_config(ep.name, ep.base_url) is MISTRAL
    use_stream = bool(stream and ep.num_ctx is None)
    payload = {
        "model": ep.model,
        "messages": _build_messages(system_prompt, user_prompt, messages),
        "temperature": temperature,
        "stream": use_stream,
    }
    extra_body = getattr(ep, "extra_body", None) or {}
    if extra_body:
        if not isinstance(extra_body, dict):
            raise ValueError(f"Provider '{ep.name}' extra_body must be a dict")
        forbidden = {"model", "messages", "stream"}
        safe_extra = {k: v for k, v in extra_body.items() if k not in forbidden}
        # Base payload wins for critical keys; extra_body adds vendor params only.
        payload = {**safe_extra, **payload}

    if ep.num_ctx is not None:
        base_url = ep.base_url.rstrip("/").removesuffix("/v1")
        url = f"{base_url}/api/chat"
        payload = _ollama_chat_payload(payload, ep.num_ctx)

    if cancel_event is not None and getattr(cancel_event, "is_set", lambda: False)():
        raise ProviderCancelledError("Cancelled")
    if use_stream:
        started = time.monotonic()
        ttft_ms = None
        content_parts: list[str] = []
        usage = None
        finish_reason = None
        http_status = None
        error_code_header = None
        rate_headers: dict[str, str] = {}
        last_data = None
        response_model = None
        system_fingerprint = None
        try:
            for event in _post_sse_via_safe_utils(url, payload, api_key=api_key, timeout=ep.timeout, lan_allowlist=ep.lan_allowlist, cancel_event=cancel_event):
                if "__rate_limit_headers__" in event:
                    rate_headers = dict(event.get("__rate_limit_headers__") or {})
                    http_status = event.get("__http_status__")
                    error_code_header = event.get("__error_code_header__")
                    continue
                last_data = event
                profile_status = (
                    ep.error_policy.embedded_profile_status(event, http_status) if ep.error_policy else None
                )
                if event.get("error") is not None or event.get("type") == "error" or profile_status is not None:
                    error = ErrorParser(ep.name, MISTRAL if is_mistral else OPENAI_COMPATIBLE).parse(
                        event, http_status=http_status, profile_status=profile_status,
                    )
                    if error is not None:
                        exc = ProviderResponseError(error)
                        exc.error_code_header = error_code_header
                        raise exc
                if isinstance(event.get("usage"), dict):
                    usage = event.get("usage")
                if event.get("model") is not None:
                    response_model = str(event.get("model"))
                if event.get("system_fingerprint") is not None:
                    system_fingerprint = str(event.get("system_fingerprint"))
                choices = event.get("choices")
                choice0 = choices[0] if isinstance(choices, list) and choices else {}
                if isinstance(choice0, dict):
                    delta = choice0.get("delta") or {}
                    if isinstance(delta, dict):
                        piece = delta.get("content")
                        if isinstance(piece, str) and piece:
                            if ttft_ms is None:
                                ttft_ms = (time.monotonic() - started) * 1000
                            content_parts.append(piece)
                            if on_text_delta is not None:
                                on_text_delta(piece)
                        elif isinstance(piece, list):
                            text = "".join(
                                p.get("text", "") for p in piece
                                if isinstance(p, dict) and p.get("type") == "text" and isinstance(p.get("text"), str)
                            )
                            if text:
                                if ttft_ms is None:
                                    ttft_ms = (time.monotonic() - started) * 1000
                                content_parts.append(text)
                                if on_text_delta is not None:
                                    on_text_delta(text)
                    fr = choice0.get("finish_reason")
                    if fr:
                        finish_reason = fr
            content = "".join(content_parts)
            return CompletionResult(
                content=content,
                usage=usage,
                raw=last_data,
                finish_reason=finish_reason,
                http_status=http_status,
                rate_limit_headers=rate_headers,
                ttft_ms=ttft_ms,
                response_model=response_model,
                system_fingerprint=system_fingerprint,
            )
        except SafeHTTPError as exc:
            http_error = _as_http_error(exc)
            if http_error is not None:
                raise http_error from exc
            raise RuntimeError(str(exc)) from exc
        except urllib.error.HTTPError:
            raise
        except urllib.error.URLError as exc:
            raise RuntimeError(f"Network error: {exc.reason}") from exc
        except (json.JSONDecodeError, UnicodeDecodeError, KeyError, IndexError, TypeError) as exc:
            raise RuntimeError(f"Invalid streaming response: {exc}") from exc

    last_exc: Exception | None = None
    attempts = max(1, retries + 1)
    for attempt in range(attempts):
        try:
            response = _post_json_via_safe_utils(
                url,
                payload,
                api_key=api_key,
                timeout=ep.timeout,
                lan_allowlist=ep.lan_allowlist,
            )
            data = _ollama_chat_response(response.data) if ep.num_ctx is not None else response.data
            choices = data.get("choices")
            profile_status = (
                ep.error_policy.embedded_profile_status(data, response.http_status) if ep.error_policy else None
            )
            if (
                data.get("error") is not None
                or data.get("type") == "error"
                or not choices
                or is_http_error_status(data.get("code"))
                or is_http_error_status(data.get("status"))
                or profile_status is not None
                or (is_mistral and data.get("object") in ("error", "Error"))
            ):
                error = ErrorParser(ep.name, MISTRAL if is_mistral else OPENAI_COMPATIBLE).parse(
                    data,
                    http_status=response.http_status,
                    retry_after_header=response.retry_after_header,
                    profile_status=profile_status,
                )
                if error is not None:
                    raise ProviderResponseError(error, response)
            choice0 = choices[0] if isinstance(choices, list) and choices else {}
            msg = choice0.get("message", {}) if isinstance(choice0, dict) else {}
            content = msg.get("content")
            if is_mistral and isinstance(content, list):
                content = "".join(
                    part["text"] for part in content
                    if isinstance(part, dict)
                    and part.get("type") == "text"
                    and isinstance(part.get("text"), str)
                )
            usage = data.get("usage")
            finish_reason = choice0.get("finish_reason") if isinstance(choice0, dict) else None
            return CompletionResult(
                content=content if isinstance(content, str) else str(content or ""),
                usage=usage if isinstance(usage, dict) else None,
                raw=data,
                finish_reason=str(finish_reason) if finish_reason is not None else None,
                http_status=response.http_status,
                rate_limit_headers=response.rate_limit_headers,
                response_model=str(data.get("model")) if data.get("model") is not None else None,
                system_fingerprint=str(data.get("system_fingerprint")) if data.get("system_fingerprint") is not None else None,
            )
        except urllib.error.HTTPError:
            # The router handles HTTP errors, cooldowns, and fallbacks.
            raise
        except SafeHTTPError as e:
            http_err = _as_http_error(e)
            if http_err is not None:
                raise http_err from e
            # Retry other SafeHTTPError failures when attempts remain.
            last_exc = e
            if attempt < attempts - 1:
                time.sleep(backoff_seconds * (2 ** attempt))
                continue
            raise
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError, json.JSONDecodeError, ValueError, KeyError) as e:
            last_exc = e
            if attempt < attempts - 1:
                time.sleep(backoff_seconds * (2 ** attempt))
                continue
            raise
    if last_exc:
        raise last_exc
    raise RuntimeError("Unknown chat completion error")


def post_chat_completion(
    ep: ProviderEndpoint,
    api_key: str,
    system_prompt: str | None = None,
    user_prompt: str | None = None,
    temperature: float = 0.1,
    retries: int = 0,
    backoff_seconds: float = 1.0,
    messages: list[dict] | None = None,
) -> str:
    result = post_chat_completion_result(
        ep=ep,
        api_key=api_key,
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        temperature=temperature,
        retries=retries,
        backoff_seconds=backoff_seconds,
        messages=messages,
    )
    return result.content if hasattr(result, "content") else str(result)
