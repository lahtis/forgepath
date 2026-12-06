"""UI state models for the GTK4 client."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class UIState:
    active_project: str | None = None
    recent_projects: list[str] = field(default_factory=list)
