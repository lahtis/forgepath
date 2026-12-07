from __future__ import annotations

import json
import urllib.parse
import urllib.request
from typing import Any

from forgepath.core.utils import SafeHTTPError, safe_http_post, safe_local_urlopen, safe_urlopen
from forgepath.core.utils.safe_http_common import (
    MAX_RESPONSE_BYTES,
    SHL_USER_AGENT,
    read_limited_response,
)

from ..utils.env import get_env


def _safe_http_get_json(url: str, timeout: float = 10.0, headers: dict[str, str] | None = None) -> Any:
    req_headers = {"Accept": "application/json", "User-Agent": "forgepath/0.1"}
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
    """Fetch package metadata from registry APIs (PyPI/npm/crates.io). Prefer before guessing package names/APIs. Version-specific when provided."""
    eco = (ecosystem or "pypi").lower()
    if eco == "pypi":
        if version:
            url = f"https://pypi.org/pypi/{urllib.parse.quote(name)}/{urllib.parse.quote(version)}/json"
        else:
            url = f"https://pypi.org/pypi/{urllib.parse.quote(name)}/json"
        data = _safe_http_get_json(url)
        info = data.get("info", {}) if isinstance(data, dict) else {}
        releases = list((data.get("releases") or {}).keys()) if isinstance(data, dict) else []
        urls = data.get("urls") or []
        upload_time = None
        if isinstance(urls, list) and urls:
            upload_time = (urls[0] or {}).get("upload_time_iso_8601") or (urls[0] or {}).get("upload_time")
        resolved_version = info.get("version") or version
        out = {
            "source": "pypi",
            "source_priority": "package-registry",
            "name": info.get("name") or name,
            "version": resolved_version,
            "summary": info.get("summary"),
            "requires_python": info.get("requires_python"),
            "license": info.get("license"),
            "home_page": info.get("home_page"),
            "project_url": info.get("project_url") or info.get("package_url"),
            "project_urls": info.get("project_urls") or {},
            "yanked": info.get("yanked"),
            "available_versions_tail": releases[-10:],
            "release_time": upload_time,
            "freshness": "live-registry",
            "freshness_note": "Live registry response (PyPI JSON API). Verify compatibility and API version in the target environment.",
        }
        warnings = []
        if info.get("yanked"):
            warnings.append("Requested/resolved version is yanked; prefer a non-yanked version.")
        if not resolved_version:
            warnings.append("No resolved version returned; avoid assuming latest API behavior.")
        if warnings:
            out["warnings"] = warnings
        return out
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
        resolved_version = data.get("version") or version
        out = {
            "source": "npm",
            "source_priority": "package-registry",
            "name": data.get("name") or name,
            "version": resolved_version,
            "description": data.get("description"),
            "license": data.get("license"),
            "homepage": data.get("homepage"),
            "repository": data.get("repository"),
            "dependencies_count": len(deps) if isinstance(deps, dict) else None,
            "dependencies_sample": list(deps.keys())[:20] if isinstance(deps, dict) else [],
            "deprecated": data.get("deprecated"),
            "freshness": "live-registry",
            "freshness_note": "Live registry response (npm registry). Verify version/API compatibility.",
        }
        warnings = []
        if data.get("deprecated"):
            warnings.append(f"Package/version is deprecated: {data.get('deprecated')}")
        if not resolved_version:
            warnings.append("No resolved version returned; avoid assuming latest API behavior.")
        if warnings:
            out["warnings"] = warnings
        return out
    if eco in {"crates", "crates.io", "cargo"}:
        if version:
            url = f"https://crates.io/api/v1/crates/{urllib.parse.quote(name)}/{urllib.parse.quote(version)}"
            data = _safe_http_get_json(url)
            ver = (data.get("version") or {}) if isinstance(data, dict) else {}
            crate = (data.get("crate") or {}) if isinstance(data, dict) else {}
            out = {
                "source": "crates.io",
                "source_priority": "package-registry",
                "name": crate.get("id") or name,
                "version": ver.get("num") or version,
                "description": crate.get("description"),
                "license": ver.get("license"),
                "homepage": crate.get("homepage"),
                "repository": crate.get("repository"),
                "documentation": crate.get("documentation"),
                "yanked": ver.get("yanked"),
                "freshness": "live-registry",
                "freshness_note": "Live registry response (crates.io API). Verify crate/version and API usage.",
            }
            if ver.get("yanked"):
                out["warnings"] = ["Requested/resolved crate version is yanked; prefer a non-yanked version."]
            return out
        url = f"https://crates.io/api/v1/crates/{urllib.parse.quote(name)}"
        data = _safe_http_get_json(url)
        crate = (data.get("crate") or {}) if isinstance(data, dict) else {}
        versions = data.get("versions") or [] if isinstance(data, dict) else []
        latest = crate.get("max_stable_version") or crate.get("newest_version") or (versions[0].get("num") if versions else version)
        return {
            "source": "crates.io",
            "source_priority": "package-registry",
            "name": crate.get("id") or name,
            "version": latest,
            "description": crate.get("description"),
            "homepage": crate.get("homepage"),
            "repository": crate.get("repository"),
            "documentation": crate.get("documentation"),
            "available_versions_tail": [v.get("num") for v in versions[:10] if isinstance(v, dict)],
            "freshness": "live-registry",
            "freshness_note": "Live registry response (crates.io API). Verify crate/version and API usage.",
        }
    if eco in {"maven", "mvn", "maven-central"}:
        raw = (name or "").strip()
        group = artifact = None
        if ":" in raw:
            parts = raw.split(":")
            if len(parts) >= 2:
                group, artifact = parts[0], parts[1]
        elif "/" in raw:
            parts = raw.split("/")
            if len(parts) >= 2:
                group, artifact = parts[0], parts[1]
        if not group or not artifact:
            raise ValueError("Maven package name must be 'group:artifact' (or group/artifact)")
        if version:
            url = (
                "https://search.maven.org/solrsearch/select?"
                + urllib.parse.urlencode({"q": f'g:"{group}" AND a:"{artifact}" AND v:"{version}"', "rows": "5", "wt": "json"})
            )
        else:
            url = (
                "https://search.maven.org/solrsearch/select?"
                + urllib.parse.urlencode({"q": f'g:"{group}" AND a:"{artifact}"', "rows": "5", "wt": "json", "core": "gav"})
            )
        data = _safe_http_get_json(url)
        resp = (data.get("response") or {}) if isinstance(data, dict) else {}
        docs = resp.get("docs") or []
        top = docs[0] if docs else {}
        latest = top.get("v") or top.get("latestVersion") or version
        versions = [d.get("v") for d in docs if isinstance(d, dict) and d.get("v")]
        return {
            "source": "maven-central",
            "source_priority": "package-registry",
            "name": f"{group}:{artifact}",
            "group": group,
            "artifact": artifact,
            "version": latest,
            "repository": top.get("repositoryId"),
            "available_versions_tail": versions[:10],
            "freshness": "live-registry",
            "freshness_note": "Live registry response (Maven Central Solr search API). Verify coordinates/version compatibility.",
        }
    if eco in {"nuget"}:
        pkg = (name or "").strip()
        if not pkg:
            raise ValueError("NuGet package name is required")
        # Use NuGet search/query API (stable, JSON)
        url = "https://azuresearch-usnc.nuget.org/query?" + urllib.parse.urlencode({"q": f"packageid:{pkg}", "take": "1"})
        data = _safe_http_get_json(url)
        items = ((data or {}).get("data") or []) if isinstance(data, dict) else []
        top = items[0] if items else {}
        versions = [v.get("version") for v in (top.get("versions") or []) if isinstance(v, dict) and v.get("version")]
        latest = version or top.get("version") or (versions[-1] if versions else None)
        return {
            "source": "nuget",
            "source_priority": "package-registry",
            "name": top.get("id") or pkg,
            "version": latest,
            "description": top.get("description") or top.get("summary"),
            "license": (top.get("licenseExpression") or top.get("licenseUrl")),
            "project_url": top.get("projectUrl"),
            "repository": (top.get("repository") or {}),
            "available_versions_tail": versions[-10:],
            "total_downloads": top.get("totalDownloads"),
            "freshness": "live-registry",
            "freshness_note": "Live registry response (NuGet search API). Verify package/version compatibility.",
        }
    if eco in {"rubygems", "gem", "gems"}:
        pkg = (name or "").strip()
        if not pkg:
            raise ValueError("RubyGems package name is required")
        url = f"https://rubygems.org/api/v1/gems/{urllib.parse.quote(pkg)}.json"
        data = _safe_http_get_json(url)
        if not isinstance(data, dict):
            data = {}
        latest = version or data.get("version")
        out = {
            "source": "rubygems",
            "source_priority": "package-registry",
            "name": data.get("name") or pkg,
            "version": latest,
            "summary": data.get("info") or data.get("description"),
            "license": data.get("licenses") or data.get("license"),
            "homepage": data.get("homepage_uri"),
            "repository": data.get("source_code_uri") or data.get("project_uri"),
            "documentation": data.get("documentation_uri"),
            "downloads": data.get("downloads"),
            "freshness": "live-registry",
            "freshness_note": "Live registry response (RubyGems API). Verify gem/version compatibility.",
        }
        if version:
            out["requested_version"] = version
        return out
    if eco in {"go", "golang", "gomod"}:
        module = (name or "").strip()
        if not module:
            raise ValueError("Go module name is required")
        # proxy.golang.org expects escaped module path; '/' stays as '/' for most cases, but quote safely
        mod_esc = urllib.parse.quote(module, safe="/")
        latest_url = f"https://proxy.golang.org/{mod_esc}/@latest"
        data = _safe_http_get_json(latest_url)
        if not isinstance(data, dict):
            data = {}
        latest = version or data.get("Version")
        out = {
            "source": "go-proxy",
            "source_priority": "package-registry",
            "name": module,
            "version": latest,
            "time": data.get("Time"),
            "freshness": "live-registry",
            "freshness_note": "Live registry response (Go module proxy). Verify module/version compatibility.",
        }
        # best-effort versions list (plain text)
        try:
            list_url = f"https://proxy.golang.org/{mod_esc}/@v/list"
            req = urllib.request.Request(list_url, headers={"User-Agent":"forgepath/0.1"}, method="GET")
            with safe_urlopen(req, timeout=10.0) as resp:
                raw = read_limited_response(resp, MAX_RESPONSE_BYTES).decode("utf-8", errors="replace")
            versions = [ln.strip() for ln in raw.splitlines() if ln.strip()]
            if versions:
                out["available_versions_tail"] = versions[-10:]
        except Exception:
            pass
        if version:
            out["requested_version"] = version
        return out
    raise ValueError(f"Unsupported ecosystem: {ecosystem} (supported: pypi, npm, crates.io, maven, nuget, rubygems, go)")


def fetch_docs(library: str, ecosystem: str = "pypi", version: str | None = None) -> dict[str, Any]:
    """Fetch version-specific package documentation pointers/summary (registry-backed). Prefer over web search for library docs."""
    info = package_info(library, ecosystem=ecosystem, version=version)
    eco = ecosystem.lower()
    docs_urls = []
    if eco == "pypi":
        purls = info.get("project_urls") or {}
        for k, v in purls.items():
            if not v:
                continue
            kl = str(k).lower()
            if "doc" in kl or "documentation" in kl or "home" in kl or "source" in kl or "changelog" in kl:
                docs_urls.append({"label": k, "url": v})
        if info.get("project_url"):
            docs_urls.append({"label": "project", "url": info.get("project_url")})
    elif eco == "npm":
        if info.get("homepage"):
            docs_urls.append({"label": "homepage", "url": info.get("homepage")})
        repo = info.get("repository")
        if isinstance(repo, dict) and repo.get("url"):
            docs_urls.append({"label": "repository", "url": repo.get("url")})
        elif isinstance(repo, str):
            docs_urls.append({"label": "repository", "url": repo})
    elif eco in {"crates", "crates.io", "cargo"}:
        for key in ("documentation", "homepage", "repository"):
            val = info.get(key)
            if val:
                docs_urls.append({"label": key, "url": val})
    # de-dup
    seen = set()
    uniq = []
    for d in docs_urls:
        u = d.get("url")
        if not u or u in seen:
            continue
        seen.add(u)
        uniq.append(d)
    warnings = list(info.get("warnings") or [])
    if not (info.get("version") or version):
        warnings.append("Documentation metadata is not version-pinned; verify API against the actual dependency version in use.")
    if not uniq:
        warnings.append("No direct documentation links discovered; consult official project sources for the resolved version.")
    out = {
        "library": library,
        "ecosystem": ecosystem,
        "version": info.get("version") or version,
        "source": info.get("source", ecosystem),
        "source_priority": "versioned-docs/registry-backed",
        "summary": info.get("summary") or info.get("description"),
        "documentation_links": uniq[:10],
        "freshness": info.get("freshness", "live-registry"),
        "freshness_note": info.get("freshness_note"),
        "source_note": "Registry-backed/version-aware metadata. Prefer official docs for the resolved version; treat external examples as potentially stale.",
    }
    if warnings:
        out["warnings"] = warnings
    return out


def _searxng_search(base_url: str, query: str, limit: int) -> list[dict[str, str]]:
    loopback_hosts = {"localhost", "127.0.0.1", "::1"}
    try:
        base = urllib.parse.urlsplit(base_url)
        port = base.port
    except ValueError as exc:
        raise SafeHTTPError("Invalid FORGEPATH_SEARXNG_URL.", kind="security") from exc
    if (
        base.scheme not in {"http", "https"} or base.hostname not in loopback_hosts
        or base.username is not None or base.password is not None or base.query or base.fragment
        or port == 0
    ):
        raise SafeHTTPError(
            "FORGEPATH_SEARXNG_URL must be a loopback HTTP(S) URL without credentials, query, or fragment.",
            kind="security",
        )
    path = base.path.rstrip("/")
    if not path.endswith("/search"):
        path += "/search"
    search_url = base._replace(path=path, query=urllib.parse.urlencode({"q": query, "format": "json"}))
    request = urllib.request.Request(
        search_url.geturl(), headers={"Accept": "application/json", "User-Agent": SHL_USER_AGENT},
    )
    try:
        with safe_local_urlopen(
            request, allowed_hosts=loopback_hosts,
            allowed_ports={port or (443 if base.scheme == "https" else 80)}, direct=True,
        ) as response:
            payload = read_limited_response(response, MAX_RESPONSE_BYTES)
    except SafeHTTPError as exc:
        if exc.status_code == 403:
            raise SafeHTTPError(
                "SearXNG returned HTTP 403. Check that json is enabled under search.formats in settings.yml.",
                kind=exc.kind, status_code=403,
            ) from exc
        raise
    try:
        data = json.loads(payload)
    except (ValueError, RecursionError) as exc:
        raise SafeHTTPError("SearXNG returned invalid JSON.", kind="invalid_response") from exc
    rows = data.get("results") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        raise SafeHTTPError("SearXNG returned an invalid results list.", kind="invalid_response")
    results: list[dict[str, str]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        url = row.get("url")
        if not isinstance(url, str) or not url.startswith(("https://", "http://")):
            continue
        title, content = row.get("title"), row.get("content")
        results.append({
            "url": url,
            "title": title[:300] if isinstance(title, str) else "",
            "snippet": content[:1000] if isinstance(content, str) else "",
        })
        if len(results) >= limit:
            break
    return results


def web_search(query: str, max_results: int = 5) -> dict[str, Any]:
    """Limited web search tool (opt-in/configured). LAST RESORT for error messages/issues/examples only.

    Policy: do not use for repo-local code, file paths, or secrets. Prefer repository tools and package_info/fetch_docs first.
    Requires FORGEPATH_SEARXNG_URL or FORGEPATH_SEARCH_API_URL.
    """
    q = (query or "").strip()
    if not q:
        return {"error": "empty query"}
    # basic safety/policy guard: avoid obvious local paths/secrets-looking queries
    sensitive_tokens = ["/home/", "C:\\\\", "\\Users\\", "BEGIN PRIVATE KEY", "AKIA", "ghp_", "api_key=", "token="]
    if any(tok.lower() in q.lower() for tok in sensitive_tokens):
        return {
            "error": "query_rejected",
            "reason": "Query appears to contain local path or secret-like content. Web search is not allowed for such queries.",
            "policy": "Last resort only; never for repo-local paths or secrets.",
        }
    # Heuristic: repo-local/codebase questions should use local tools
    if any(x in q for x in ("src/", "tests/", "./", "../", ".py:", ".ts:", ".js:")) or q.startswith(("def ", "class ", "import ")):
        return {
            "error": "query_rejected",
            "reason": "Query looks repo-local/code-specific. Use repository tools (grep/read_file/semantic_search/git history) instead of web search.",
            "policy": "Web search is last resort for external errors/issues/examples only.",
        }
    searxng_url = get_env("FORGEPATH_SEARXNG_URL").strip()
    api_url = get_env("FORGEPATH_SEARCH_API_URL").strip()
    if not (searxng_url or api_url):
        return {
            "status": "not_configured",
            "query": q,
            "source_priority": "last-resort-external",
            "message": "Web search is not configured. Set FORGEPATH_SEARXNG_URL for local SearXNG, or FORGEPATH_SEARCH_API_URL for a trusted JSON search endpoint.",
            "policy": "Last resort only: use for error messages/issues/examples; not for repo-local information.",
        }
    try:
        limit = max(1, min(int(max_results), 10))
        if searxng_url:
            data = {"results": _searxng_search(searxng_url, q, limit)}
        else:
            api_key = get_env("FORGEPATH_SEARCH_API_KEY").strip()
            headers = {"Authorization": f"Bearer {api_key}"} if api_key else None
            data = safe_http_post(api_url, {"query": q, "max_results": limit}, timeout=10.0, headers=headers)
    except SafeHTTPError as e:
        return {"status": "error", "query": q, "error": str(e), "kind": getattr(e, "kind", None)}
    except Exception as e:
        return {"status": "error", "query": q, "error": str(e)}
    return {
        "status": "ok",
        "query": q,
        "source_priority": "last-resort-external",
        "freshness": "external-live",
        "freshness_note": "External search results may be stale or context-mismatched; verify against version-specific official sources.",
        "results": data.get("results") if isinstance(data, dict) else data,
        "raw": data if isinstance(data, dict) and "results" not in data else None,
    }
