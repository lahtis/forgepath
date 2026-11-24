from __future__ import annotations

import io
import json
import socket
import time
import urllib.error
from dataclasses import dataclass
from email.message import Message
from urllib.parse import urlsplit

from coding_agent.core.errors import ErrorParser, NormalizedError, OPENAI_COMPATIBLE
from coding_agent.core.errors.parser import is_http_error_status
from coding_agent.core.utils import (
    SafeHTTPError,
    is_allowed_local_url,
    is_safe_url,
)
from coding_agent.core.utils.safe_http import safe_http_post_response
from coding_agent.core.utils.safe_http_common import JSONPostResponse
from coding_agent.core.utils.safe_local_http import safe_local_http_post_response


@dataclass
class ProviderEndpoint:
    name: str
    base_url: str
    model: str
    api_key_env: str = ""
    timeout: int = 120
    max_ctx: int = 4096
    supports_tools: bool = False
    supports_json_mode: bool | None = None
    tier: str = "paid"  # local | free | paid
    cost_in: float = 0.0
    cost_out: float = 0.0


@dataclass
class CompletionResult:
    content: str
    usage: dict | None = None
    raw: dict | None = None
    finish_reason: str | None = None


class ProviderResponseError(Exception):
    """A provider reported a JSON error in an HTTP 200 response."""

    def __init__(self, normalized: NormalizedError) -> None:
        super().__init__(normalized.message or normalized.code)
        self.normalized = normalized


def _as_http_error(exc: SafeHTTPError) -> urllib.error.HTTPError | None:
    """Carry status, bounded body, and Retry-After to the router's HTTP error parser."""
    if exc.kind != "http_status" or exc.status_code is None:
        return None
    body = (exc.response_body or "").encode("utf-8", errors="replace")
    headers = Message()
    if exc.retry_after_header is not None:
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
) -> JSONPostResponse:
    headers = {"Authorization": f"Bearer {api_key}"}

    # Sisäiset/paikalliset endpointit (esim. Ollama)
    try:
        parsed = urlsplit(url)
        host = (parsed.hostname or "").lower()
        port = parsed.port or (443 if parsed.scheme.lower() == "https" else 80)
    except Exception:
        host, port = "", 0

    local_ports = set(allowed_local_ports or {80, 443, 8000, 8080, 11434, 5000})
    # Salli konfiguroitu paikallinen portti vaikka ei olisi oletuslistassa
    if host in {"localhost", "127.0.0.1", "::1"} and port:
        local_ports.add(port)

    if is_allowed_local_url(url, allowed_ports=local_ports):
        return safe_local_http_post_response(
            url, payload, timeout=timeout, headers=headers, allowed_ports=local_ports
        )

    # Ulkoiset/public endpointit (HTTPS + julkinen IP)
    if is_safe_url(url):
        return safe_http_post_response(url, payload, timeout=timeout, headers=headers)

    raise ValueError(
        f"Endpoint-URL ei ole sallittu turvallisille HTTP-kutsuille: {url} "
        "(odotettiin sallittu paikallinen endpoint tai julkinen HTTPS-endpoint)"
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


def post_chat_completion_result(
    ep: ProviderEndpoint,
    api_key: str,
    system_prompt: str | None = None,
    user_prompt: str | None = None,
    temperature: float = 0.1,
    retries: int = 0,
    backoff_seconds: float = 1.0,
    messages: list[dict] | None = None,
) -> CompletionResult:
    url = f"{ep.base_url.rstrip('/')}/chat/completions"
    payload = {
        "model": ep.model,
        "messages": _build_messages(system_prompt, user_prompt, messages),
        "temperature": temperature,
        "stream": False,
    }

    last_exc: Exception | None = None
    attempts = max(1, retries + 1)
    for attempt in range(attempts):
        try:
            response = _post_json_via_safe_utils(
                url,
                payload,
                api_key=api_key,
                timeout=ep.timeout,
            )
            data = response.data
            choices = data.get("choices")
            if (
                data.get("error") is not None
                or data.get("type") == "error"
                or not choices
                or is_http_error_status(data.get("code"))
                or is_http_error_status(data.get("status"))
            ):
                error = ErrorParser(ep.name, OPENAI_COMPATIBLE).parse(
                    data,
                    http_status=response.http_status,
                    retry_after_header=response.retry_after_header,
                )
                if error is not None:
                    raise ProviderResponseError(error)
            choice0 = choices[0] if isinstance(choices, list) and choices else {}
            msg = choice0.get("message", {}) if isinstance(choice0, dict) else {}
            content = msg.get("content")
            usage = data.get("usage")
            finish_reason = choice0.get("finish_reason") if isinstance(choice0, dict) else None
            return CompletionResult(
                content=content if isinstance(content, str) else str(content or ""),
                usage=usage if isinstance(usage, dict) else None,
                raw=data,
                finish_reason=str(finish_reason) if finish_reason is not None else None,
            )
        except urllib.error.HTTPError:
            # HTTP-virheet (ml. 4xx/5xx) käsitellään routerin tasolla (cooldown/fallback)
            raise
        except SafeHTTPError as e:
            http_err = _as_http_error(e)
            if http_err is not None:
                raise http_err from e
            # Muut SafeHTTPErrorit (timeout/transport/invalid_response/security...) -> retry kuten aiemmin
            last_exc = e
            if attempt < attempts - 1:
                time.sleep(backoff_seconds * (2 ** attempt))
                continue
            raise
        except (urllib.error.URLError, TimeoutError, socket.timeout, ConnectionError, OSError, json.JSONDecodeError, ValueError, KeyError) as e:
            last_exc = e
            if attempt < attempts - 1:
                time.sleep(backoff_seconds * (2 ** attempt))
                continue
            raise
    if last_exc:
        raise last_exc
    raise RuntimeError("Tuntematon virhe chat completion -kutsussa")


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
