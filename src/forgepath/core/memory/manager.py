from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..config import AgentConfig
from .providers.base import MemoryProvider, MemoryRecord, MemorySearchResult
from .providers.null import NullMemoryProvider
from .providers.sqlite import SqliteMemoryProvider


@dataclass
class MemoryAccessDecision:
    allowed: bool
    reason: str = ""
    provider: str = "none"
    project_id: str = ""


class MemoryManager:
    def __init__(
        self,
        config: AgentConfig,
        *,
        repo_path: str | Path | None = None,
        audit_log: Any | None = None,
    ) -> None:
        self.config = config
        self.repo_path = Path(repo_path).resolve() if repo_path else None
        self.audit_log = audit_log
        self._provider: MemoryProvider | None = None

    @property
    def enabled(self) -> bool:
        mem = getattr(self.config, "memory", None)
        return bool(mem and getattr(mem, "enabled", False) and str(getattr(mem, "provider", "none")) != "none")

    @property
    def project_id(self) -> str:
        mem = getattr(self.config, "memory", None)
        if mem and not bool(getattr(mem, "project_isolation", True)):
            return "global"
        if self.repo_path is not None:
            return str(self.repo_path)
        return "unknown-project"

    def provider(self) -> MemoryProvider:
        if self._provider is not None:
            return self._provider
        mem = getattr(self.config, "memory", None)
        if not mem or not bool(getattr(mem, "enabled", False)):
            self._provider = NullMemoryProvider()
            return self._provider
        provider_name = str(getattr(mem, "provider", "none") or "none").strip().lower()
        if provider_name == "sqlite":
            path = str(getattr(getattr(mem, "providers", None), "sqlite", None).path if getattr(getattr(mem, "providers", None), "sqlite", None) else "~/.local/share/forgepath/memory.db")
            self._provider = SqliteMemoryProvider(path)
            return self._provider
        if provider_name in {"gbrain", "mcp"}:
            # External memory adapters require separate explicit integration/permissions.
            # Keep safe default: no implicit remote memory access.
            if bool(getattr(mem, "fail_open", True)):
                self._provider = NullMemoryProvider()
                return self._provider
            raise RuntimeError(f"Memory provider '{provider_name}' is not configured in this build")
        self._provider = NullMemoryProvider()
        return self._provider

    def close(self) -> None:
        prov = self._provider
        self._provider = None
        if prov is not None:
            try:
                prov.close()
            except Exception:
                pass

    def _audit(self, action: str, decision: MemoryAccessDecision, **details: Any) -> None:
        audit = self.audit_log
        if not audit or not getattr(audit, "enabled", False):
            return
        try:
            from ..audit import AuditEvent, now_iso, get_request_id
            event = AuditEvent(
                timestamp=now_iso(),
                request_id=get_request_id(),
                event_type="memory",
                tool=f"memory.{action}",
                args_summary=str({k: v for k, v in details.items() if k != "content"})[:500],
                outcome="success" if decision.allowed else "blocked",
                source="memory",
                details={"reason": decision.reason, "provider": decision.provider, "project_id": decision.project_id, **details},
            )
            audit.record(event)
        except Exception:
            return

    def _deny(self, reason: str) -> MemoryAccessDecision:
        prov = getattr(getattr(self.config, "memory", None), "provider", "none")
        return MemoryAccessDecision(False, reason=reason, provider=str(prov), project_id=self.project_id)

    def can_search(self) -> MemoryAccessDecision:
        mem = getattr(self.config, "memory", None)
        if not mem or not bool(getattr(mem, "enabled", False)):
            return self._deny("memory_disabled")
        if str(getattr(mem, "provider", "none")) == "none":
            return self._deny("memory_provider_none")
        return MemoryAccessDecision(True, reason="ok", provider=str(getattr(mem, "provider", "none")), project_id=self.project_id)

    def can_write(self, *, allow_write: bool = False) -> MemoryAccessDecision:
        mem = getattr(self.config, "memory", None)
        if not mem or not bool(getattr(mem, "enabled", False)):
            return self._deny("memory_disabled")
        if not bool(getattr(mem, "allow_write", False)):
            return self._deny("memory_write_disabled_by_config")
        if not allow_write:
            return self._deny("memory_write_not_permitted")
        if str(getattr(mem, "provider", "none")) == "none":
            return self._deny("memory_provider_none")
        return MemoryAccessDecision(True, reason="ok", provider=str(getattr(mem, "provider", "none")), project_id=self.project_id)

    def search(self, query: str, *, limit: int | None = None, model_target_cloud: bool | None = None) -> list[MemorySearchResult]:
        mem = getattr(self.config, "memory", None)
        decision = self.can_search()
        if not decision.allowed:
            self._audit("search", decision, query=str(query)[:120])
            if mem and bool(getattr(mem, "fail_open", True)) and decision.reason == "memory_disabled":
                return []
            return []
        if model_target_cloud is True and not bool(getattr(mem, "allow_cloud_context", False)):
            deny = MemoryAccessDecision(False, reason="cloud_context_not_allowed", provider=decision.provider, project_id=self.project_id)
            self._audit("search", deny, query=str(query)[:120], model_target_cloud=True)
            return []
        lim = int(getattr(mem, "max_results", 10) or 10) if mem else 10
        if limit is not None:
            lim = min(lim, max(0, int(limit)))
        try:
            results = self.provider().search(str(query or ""), project_id=self.project_id, limit=lim)
            results = self._filter_results(results, model_target_cloud=model_target_cloud)
            self._audit("search", decision, query=str(query)[:120], result_count=len(results), model_target_cloud=model_target_cloud)
            return results
        except Exception as e:
            self._audit("search", MemoryAccessDecision(False, reason="provider_error", provider=decision.provider, project_id=self.project_id), query=str(query)[:120], error=type(e).__name__, model_target_cloud=model_target_cloud)
            if mem and bool(getattr(mem, "fail_open", True)):
                return []
            raise

    def write(self, record: MemoryRecord, *, allow_write: bool = False) -> MemoryRecord | None:
        mem = getattr(self.config, "memory", None)
        decision = self.can_write(allow_write=allow_write)
        if not decision.allowed:
            self._audit("write", decision, record_type=getattr(record, "record_type", ""))
            # permission denial must not fail-open
            if decision.reason in {"memory_write_not_permitted", "memory_provider_none", "memory_disabled"}:
                return None
            return None
        rec = MemoryRecord(
            id=record.id,
            project_id=self.project_id if (mem and bool(getattr(mem, "project_isolation", True))) else record.project_id,
            record_type=record.record_type,
            summary=record.summary,
            content=record.content,
            source=record.source,
            metadata=dict(record.metadata or {}),
            created_at=record.created_at,
            updated_at=record.updated_at,
        )
        try:
            saved = self.provider().write(rec)
            self._audit("write", decision, record_type=rec.record_type, record_id=saved.id)
            return saved
        except Exception as e:
            self._audit("write", MemoryAccessDecision(False, reason="provider_error", provider=decision.provider, project_id=self.project_id), record_type=rec.record_type, error=type(e).__name__)
            if mem and bool(getattr(mem, "fail_open", True)):
                return None
            raise

    def delete(self, record_id: str, *, allow_write: bool = False) -> bool:
        mem = getattr(self.config, "memory", None)
        decision = self.can_write(allow_write=allow_write)
        if not decision.allowed:
            self._audit("delete", decision, record_id=str(record_id))
            return False
        try:
            ok = bool(self.provider().delete(str(record_id), project_id=self.project_id))
            self._audit("delete", decision, record_id=str(record_id), deleted=ok)
            return ok
        except Exception as e:
            self._audit("delete", MemoryAccessDecision(False, reason="provider_error", provider=decision.provider, project_id=self.project_id), record_id=str(record_id), error=type(e).__name__)
            if mem and bool(getattr(mem, "fail_open", True)):
                return False
            raise

    def _filter_results(self, results: list[MemorySearchResult], *, model_target_cloud: bool | None = None) -> list[MemorySearchResult]:
        # First slice: local-only; filter obvious sensitive metadata flags.
        mem = getattr(self.config, "memory", None)
        allow_cloud = bool(getattr(mem, "allow_cloud_context", False)) if mem else False
        if model_target_cloud is True:
            allow_cloud = allow_cloud and True
        out: list[MemorySearchResult] = []
        for r in results:
            md = r.record.metadata if isinstance(r.record.metadata, dict) else {}
            if (not allow_cloud) and bool(md.get("cloud_only")):
                continue
            if model_target_cloud is True and not allow_cloud:
                # cloud target without explicit allow: do not leak memory records
                continue
            out.append(r)
        return out
