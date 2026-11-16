from __future__ import annotations

import json
import os
import urllib.parse
import urllib.request
from typing import Any

from coding_agent.core.utils import SafeHTTPError, safe_http_post, safe_urlopen
from coding_agent.core.utils.safe_http_common import MAX_RESPONSE_BYTES, read_limited_response


def _safe_http_get_json(url: str, timeout: float = 10.0, headers: dict[str, str] | None = None) -> Any:
    req_headers = {"Accept": "application/json", "User-Agent": "coding-agent/0.1"}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, headers=req_headers, method="GET")
    try:
        with safe_urlopen(req, timeout=timeout) as resp:
            status = getattr(resp, "status", 200)
            if status != 200:
                raise SafeHTTPError(f"HTTP status {status}", kind="http_status", status_code=status)
            raw = read_limited_response(resp, MAX_RESPONSE_BYTES)
    except SafeHTTPError:
        raise
    try:
        return json.loads(raw.decode("utf-8"))
    except Exception as e:
        raise SafeHTTPError(f"Invalid JSON response: {e}", kind="invalid_response") from e


def package_info(name: str, ecosystem: str = "pypi", version: str | None = None) -> dict[str, Any]:
    """Fetch package metadata from registry APIs (PyPI/npm). Version-specific when provided."""
    eco = (ecosystem or "pypi").lower()
    if eco == "pypi":
        if version:
            url = f"https://pypi.org/pypi/{urllib.parse.quote(name)}/{urllib.parse.quote(version)}/json"
        else:
            url = f"https://pypi.org/pypi/{urllib.parse.quote(name)}/json"
        data = _safe_http_get_json(url)
        info = data.get("info", {}) if isinstance(data, dict) else {}
        releases = list((data.get("releases") or {}).keys()) if isinstance(data, dict) else []
        return {
            "source": "pypi",
            "name": info.get("name") or name,
            "version": info.get("version") or version,
            "summary": info.get("summary"),
            "requires_python": info.get("requires_python"),
            "license": info.get("license"),
            "home_page": info.get("home_page"),
            "project_url": info.get("project_url") or info.get("package_url"),
            "project_urls": info.get("project_urls") or {},
            "yanked": info.get("yanked"),
            "available_versions_tail": releases[-10:],
            "freshness_note": "Live registry response (PyPI JSON API). Verify compatibility in target environment.",
        }
    if eco == "npm":
        # version-specific endpoint is smaller than full package metadata
        if version:
            url = f"https://registry.npmjs.org/{urllib.parse.quote(name)}/{urllib.parse.quote(version)}"
        else:
            url = f"https://registry.npmjs.org/{urllib.parse.quote(name)}/latest"
        data = _safe_http_get_json(url)
        if not isinstance(data, dict):
            raise ValueError("Unexpected npm response format")
        deps = data.get("dependencies") or {}
        return {
            "source": "npm",
            "name": data.get("name") or name,
            "version": data.get("version") or version,
            "description": data.get("description"),
            "license": data.get("license"),
            "homepage": data.get("homepage"),
            "repository": data.get("repository"),
            "dependencies_count": len(deps) if isinstance(deps, dict) else None,
            "dependencies_sample": list(deps.keys())[:20] if isinstance(deps, dict) else [],
            "freshness_note": "Live registry response (npm registry).",
        }
    raise ValueError(f"Unsupported ecosystem: {ecosystem} (supported: pypi, npm)")


def fetch_docs(library: str, ecosystem: str = "pypi", version: str | None = None) -> dict[str, Any]:
    """Fetch version-specific package documentation pointers/summary (registry-backed)."""
    info = package_info(library, ecosystem=ecosystem, version=version)
    docs_urls = []
    if ecosystem.lower() == "pypi":
        purls = info.get("project_urls") or {}
        for k, v in purls.items():
            if not v:
                continue
            kl = str(k).lower()
            if "doc" in kl or "documentation" in kl or "home" in kl or "source" in kl:
                docs_urls.append({"label": k, "url": v})
        if info.get("project_url"):
            docs_urls.append({"label": "project", "url": info.get("project_url")})
    elif ecosystem.lower() == "npm":
        if info.get("homepage"):
            docs_urls.append({"label": "homepage", "url": info.get("homepage")})
        repo = info.get("repository")
        if isinstance(repo, dict) and repo.get("url"):
            docs_urls.append({"label": "repository", "url": repo.get("url")})
        elif isinstance(repo, str):
            docs_urls.append({"label": "repository", "url": repo})
    # de-dup
    seen = set()
    uniq = []
    for d in docs_urls:
        u = d.get("url")
        if not u or u in seen:
            continue
        seen.add(u)
        uniq.append(d)
    return {
        "library": library,
        "ecosystem": ecosystem,
        "version": info.get("version") or version,
        "summary": info.get("summary") or info.get("description"),
        "documentation_links": uniq[:10],
        "freshness_note": info.get("freshness_note"),
        "source_note": "Registry-backed metadata. Use version-specific docs links; do not assume API details without verification.",
    }


def web_search(query: str, max_results: int = 5) -> dict[str, Any]:
    """Limited web search tool (opt-in/configured). Intended for error messages/issues/examples.

    Policy: last-resort only. Do not use for repo-local paths/terms or secrets.
    Requires configuration (e.g. SEARCH_API_URL/SEARCH_API_KEY or a local search endpoint).
    """
    q = (query or "").strip()
    if not q:
        return {"error": "empty query"}
    # basic safety/policy guard: avoid obvious local paths/secrets-looking queries
    if any(tok in q for tok in ["/home/", "C:\\\\", "\\Users\\", "BEGIN PRIVATE KEY", "AKIA", "ghp_"]):
        return {
            "error": "query_rejected",
            "reason": "Query appears to contain local path or secret-like content. Web search is not allowed for such queries.",
        }
    api_url = os.environ.get("CODING_AGENT_SEARCH_API_URL", "").strip()
    api_key = os.environ.get("CODING_AGENT_SEARCH_API_KEY", "").strip()
    if not api_url:
        return {
            "status": "not_configured",
            "query": q,
            "message": "Web search is not configured. Set CODING_AGENT_SEARCH_API_URL (and optional CODING_AGENT_SEARCH_API_KEY) to a trusted JSON search endpoint.",
            "policy": "Last resort only: use for error messages/issues/examples; not for repo-local information.",
        }
    # Generic POST contract: {"query": "...", "max_results": N} -> JSON object with results
    headers = {}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    try:
        data = safe_http_post(api_url, {"query": q, "max_results": max(1, min(int(max_results), 10))}, timeout=10.0, headers=headers or None)
    except SafeHTTPError as e:
        return {"status": "error", "query": q, "error": str(e), "kind": getattr(e, "kind", None)}
    except Exception as e:
        return {"status": "error", "query": q, "error": str(e)}
    return {
        "status": "ok",
        "query": q,
        "freshness_note": "External search results; verify against version-specific sources.",
        "results": data.get("results") if isinstance(data, dict) else data,
        "raw": data if isinstance(data, dict) and "results" not in data else None,
    }
