from __future__ import annotations

import json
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
