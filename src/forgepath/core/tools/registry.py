from __future__ import annotations

import inspect
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .spec import build_parameters_schema
from .validation import ToolValidationError, validate_tool_args

try:
    from ..audit import AuditEvent, AuditLog, get_request_id, now_iso, summarize_args
except Exception:  # pragma: no cover
    AuditEvent = None  # type: ignore
    AuditLog = None  # type: ignore
    def get_request_id():
        return None
    def now_iso():
        return ""
    def summarize_args(args, max_items=12):
        return "{}"


@dataclass
class Tool:
    name: str
    description: str
    func: Callable[..., Any]
    parameters: dict[str, Any] = field(default_factory=dict)
    risk: str = "low"  # low|medium|high
    idempotent: bool = True
    priority_group: str = ""  # e.g. repo, git, docs, registry, web, validation
    source_type: str = ""     # e.g. local, history, external-docs, external-registry, external-web
    use_when: str = ""

    @classmethod
    def from_func(
        cls,
        func: Callable[..., Any],
        *,
        name: str | None = None,
        description: str | None = None,
        risk: str = "low",
        idempotent: bool = True,
        parameters: dict[str, Any] | None = None,
        priority_group: str = "",
        source_type: str = "",
        use_when: str = "",
    ) -> Tool:
        return cls(
            name=name or func.__name__,
            description=(description or inspect.getdoc(func) or "").strip(),
            func=func,
            parameters=parameters or build_parameters_schema(func),
            risk=risk,
            idempotent=idempotent,
            priority_group=priority_group,
            source_type=source_type,
            use_when=use_when,
        )

    def spec(self) -> dict[str, Any]:
        spec: dict[str, Any] = {
            "name": self.name,
            "description": self.description,
            "parameters": self.parameters,
            "risk": self.risk,
            "idempotent": self.idempotent,
        }
        if self.priority_group:
            spec["priority_group"] = self.priority_group
        if self.source_type:
            spec["source_type"] = self.source_type
        if self.use_when:
            spec["use_when"] = self.use_when
        return spec

    def to_openai(self) -> dict[str, Any]:
        """Export as OpenAI chat-completions tool schema."""
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters or {"type": "object", "properties": {}},
            },
        }

    def to_anthropic(self) -> dict[str, Any]:
        """Export as Anthropic tool schema."""
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": self.parameters or {"type": "object", "properties": {}},
        }

    def to_gemini(self) -> dict[str, Any]:
        """Export as Gemini function declaration (parameters schema)."""
        return {
            "name": self.name,
            "description": self.description,
            "parameters": self.parameters or {"type": "object", "properties": {}},
        }

    def to_provider(self, provider_format: str) -> dict[str, Any]:
        fmt = (provider_format or "internal").lower()
        if fmt == "openai":
            return self.to_openai()
        if fmt == "anthropic":
            return self.to_anthropic()
        if fmt == "gemini":
            return self.to_gemini()
        if fmt == "internal":
            return self.spec()
        raise ValueError(f"Unsupported tool schema format: {provider_format}")

    def validate(self, args: dict[str, Any], *, repo_path: Path | None = None) -> None:
        validate_tool_args(self.name, args or {}, repo_path=repo_path)

    def run(self, **kwargs: Any) -> Any:
        return self.func(**kwargs)


def _spec_dict_to_provider(spec: dict[str, Any], provider_format: str) -> dict[str, Any]:
    fmt = (provider_format or "internal").lower()
    name = str(spec.get("name") or "")
    description = str(spec.get("description") or "")
    parameters = spec.get("parameters") if isinstance(spec.get("parameters"), dict) else {"type": "object", "properties": {}}
    if fmt == "openai":
        return {"type": "function", "function": {"name": name, "description": description, "parameters": parameters}}
    if fmt == "anthropic":
        return {"name": name, "description": description, "input_schema": parameters}
    if fmt == "gemini":
        return {"name": name, "description": description, "parameters": parameters}
    if fmt == "internal":
        return dict(spec)
    raise ValueError(f"Unsupported tool schema format: {provider_format}")


class ToolRegistry:
    def __init__(self, *, repo_path: Path | None = None, audit_log: Any | None = None) -> None:
        self._tools: dict[str, Tool] = {}
        self._factories: dict[str, Callable[[], Tool | None]] = {}
        self._lazy_specs: dict[str, dict[str, Any]] = {}
        self.repo_path = repo_path
        self.audit_log = audit_log

    def register(self, tool: Tool) -> None:
        self._tools[tool.name] = tool
        self._factories.pop(tool.name, None)
        self._lazy_specs.pop(tool.name, None)

    def register_func(self, func: Callable[..., Any], **kwargs: Any) -> Tool:
        tool = Tool.from_func(func, **kwargs)
        self.register(tool)
        return tool

    def register_lazy(self, name: str, factory: Callable[[], Tool | None], *, spec: dict[str, Any] | None = None) -> None:
        """Register a tool factory materialized on first get/execute/list. specs() can use provided spec without materializing."""
        if name not in self._tools:
            self._factories[name] = factory
            if spec is not None:
                self._lazy_specs[name] = dict(spec)

    def _materialize(self, name: str) -> Tool | None:
        if name in self._tools:
            return self._tools[name]
        factory = self._factories.get(name)
        if factory is None:
            return None
        try:
            tool = factory()
        except Exception:
            # Optional tool failed to load; remove factory to avoid repeated failures.
            self._factories.pop(name, None)
            self._lazy_specs.pop(name, None)
            return None
        self._factories.pop(name, None)
        self._lazy_specs.pop(name, None)
        if tool is not None:
            self._tools[tool.name] = tool
            return self._tools.get(name)
        return None

    def _materialize_all(self) -> None:
        for name in list(self._factories.keys()):
            self._materialize(name)

    def get(self, name: str) -> Tool | None:
        tool = self._tools.get(name)
        if tool is not None:
            return tool
        return self._materialize(name)

    def list(self) -> list[Tool]:
        self._materialize_all()
        return [self._tools[k] for k in sorted(self._tools)]

    def specs(self, provider_format: str = "internal") -> list[dict[str, Any]]:
        names = sorted(set(self._tools.keys()) | set(self._factories.keys()))
        out: list[dict[str, Any]] = []
        for name in names:
            tool = self._tools.get(name)
            if tool is not None:
                out.append(tool.to_provider(provider_format))
                continue
            lazy_spec = self._lazy_specs.get(name)
            if lazy_spec is not None:
                out.append(_spec_dict_to_provider(lazy_spec, provider_format))
                continue
            # No spec metadata; materialize as fallback.
            tool = self._materialize(name)
            if tool is not None:
                out.append(tool.to_provider(provider_format))
        return out

    def execute(self, name: str, args: dict[str, Any] | None = None, *, repo_path: Path | None = None) -> Any:
        tool = self.get(name)
        if tool is None:
            raise KeyError(f"Unknown tool: {name}")
        call_args = dict(args or {})
        effective_repo = repo_path if repo_path is not None else self.repo_path
        start = time.monotonic()
        try:
            tool.validate(call_args, repo_path=effective_repo)
        except Exception as e:
            duration_ms = int((time.monotonic() - start) * 1000)
            error_type = "validation" if isinstance(e, ToolValidationError) else type(e).__name__
            self._audit_tool_call(tool, call_args, outcome="blocked", error=e, error_type=error_type, duration_ms=duration_ms)
            raise
        try:
            result = tool.run(**call_args)
        except Exception as e:
            duration_ms = int((time.monotonic() - start) * 1000)
            self._audit_tool_call(tool, call_args, outcome="error", error=e, error_type=type(e).__name__, duration_ms=duration_ms)
            raise
        duration_ms = int((time.monotonic() - start) * 1000)
        self._audit_tool_call(tool, call_args, outcome="success", result=result, duration_ms=duration_ms)
        return result

    def _audit_tool_call(
        self,
        tool: Tool,
        args: dict[str, Any],
        outcome: str,
        result: Any = None,
        error: Exception | None = None,
        error_type: str | None = None,
        duration_ms: int | None = None,
    ) -> None:
        audit = getattr(self, "audit_log", None)
        if not audit or not getattr(audit, "enabled", False):
            return
        try:
            details = {
                "risk": getattr(tool, "risk", None),
                "idempotent": getattr(tool, "idempotent", None),
                "priority_group": getattr(tool, "priority_group", None),
                "source_type": getattr(tool, "source_type", None),
            }
            if error is not None:
                details["error"] = str(error)[:300]
            if isinstance(result, dict):
                # keep small status signals only
                for k in ("status", "exit_code", "timed_out", "blocked", "applied_files", "policy", "runner"):
                    if k in result:
                        details[k] = result.get(k)
                if "argv" in result and isinstance(result.get("argv"), list):
                    argv = [str(x) for x in result.get("argv", [])[:20]]
                    details["argv"] = argv
            tool_name = getattr(tool, "name", None)
            event = AuditEvent(
                timestamp=now_iso(),
                request_id=get_request_id(),
                event_type="tool_call",
                tool=tool_name,
                args_summary=summarize_args(args, tool_name=tool_name),
                outcome=outcome,
                source=getattr(tool, "source_type", None) or None,
                error_type=error_type,
                duration_ms=duration_ms,
                details=details,
            )
            audit.record(event)
        except Exception:
            return
