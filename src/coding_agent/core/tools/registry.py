from __future__ import annotations

import inspect
from dataclasses import dataclass, field
from typing import Any, Callable

from .spec import build_parameters_schema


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
    ) -> "Tool":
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

    def run(self, **kwargs: Any) -> Any:
        return self.func(**kwargs)


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        self._tools[tool.name] = tool

    def register_func(self, func: Callable[..., Any], **kwargs: Any) -> Tool:
        tool = Tool.from_func(func, **kwargs)
        self.register(tool)
        return tool

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def list(self) -> list[Tool]:
        return [self._tools[k] for k in sorted(self._tools)]

    def specs(self) -> list[dict[str, Any]]:
        return [t.spec() for t in self.list()]
