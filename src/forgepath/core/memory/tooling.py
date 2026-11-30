from __future__ import annotations

from pathlib import Path
from typing import Any

from ..config import AgentConfig
from ..tools.registry import Tool, ToolRegistry
from .manager import MemoryManager


def _role_chain_may_use_cloud(config: AgentConfig, role: str = "coder") -> bool:
    chain = config.role_chains.get(role) or []
    for name in chain:
        p = config.providers.get(name)
        if p is None:
            continue
        tier = str(getattr(p, "tier", "paid") or "paid").strip().lower()
        if tier != "local":
            return True
    return False


def register_memory_tools(registry: ToolRegistry, config: AgentConfig, *, repo_path: Path | None = None, audit_log: Any | None = None) -> list[str]:
    mem = getattr(config, "memory", None)
    if not mem or not bool(getattr(mem, "enabled", False)):
        return []
    if str(getattr(mem, "provider", "none")) == "none":
        return []

    # Conservative: if cloud may be used and cloud context not allowed, do not expose memory tools.
    if _role_chain_may_use_cloud(config, "coder") and not bool(getattr(mem, "allow_cloud_context", False)):
        return []

    mgr = MemoryManager(config, repo_path=repo_path, audit_log=audit_log)

    def memory_search(query: str, limit: int = 10) -> dict[str, Any]:
        """Search project memory for relevant notes/decisions. Read-only. Returns summaries; may be empty when memory is disabled or not permitted."""
        results = mgr.search(query, limit=limit, model_target_cloud=_role_chain_may_use_cloud(config, "coder"))
        return {
            "status": "ok",
            "query": query,
            "count": len(results),
            "results": [
                {
                    "id": r.record.id,
                    "type": r.record.record_type,
                    "summary": r.record.summary,
                    "content": r.record.content,
                    "source": r.record.source,
                    "score": r.score,
                    "updated_at": r.record.updated_at,
                }
                for r in results
            ],
        }

    if registry.get("memory_search") is None:
        registry.register(
            Tool.from_func(
                memory_search,
                name="memory_search",
                description="Search local project memory for relevant prior decisions/notes. Read-only; respects project isolation and cloud-context policy.",
                risk="low",
                idempotent=True,
                priority_group="memory",
                source_type="local-memory",
                use_when="When prior project decisions, constraints, or notes may be relevant.",
            )
        )
        return ["memory_search"]
    return []
