from __future__ import annotations

import json
import socket
import time
import urllib.error
import urllib.request
from dataclasses import dataclass


@dataclass
class ProviderEndpoint:
    name: str
    base_url: str
    model: str
    api_key_env: str = ""
    timeout: int = 120


def post_chat_completion(
    ep: ProviderEndpoint,
    api_key: str,
    system_prompt: str,
    user_prompt: str,
    temperature: float = 0.1,
    retries: int = 2,
    backoff_seconds: float = 1.0,
) -> str:
    url = f"{ep.base_url.rstrip('/')}/chat/completions"
    payload = {
        "model": ep.model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": temperature,
        "stream": False,
    }

    last_exc: Exception | None = None
    attempts = max(1, retries + 1)
    for attempt in range(attempts):
        try:
            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode("utf-8"),
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {api_key}",
                    "User-Agent": "coding-agent/0.1",
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=ep.timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            return data["choices"][0]["message"]["content"]
        except urllib.error.HTTPError:
            # HTTP-virheet (ml. 4xx/5xx) käsitellään routerin tasolla (cooldown/fallback)
            raise
        except (urllib.error.URLError, TimeoutError, socket.timeout, ConnectionError, OSError, json.JSONDecodeError) as e:
            last_exc = e
            if attempt < attempts - 1:
                time.sleep(backoff_seconds * (2 ** attempt))
                continue
            raise
    if last_exc:
        raise last_exc
    raise RuntimeError("Tuntematon virhe chat completion -kutsussa")
