from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass
class MemoryRecord:
    id: str
    project_id: str
    record_type: str
    summary: str
    content: str = ""
    source: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)
    created_at: float = 0.0
    updated_at: float = 0.0


@dataclass
class MemorySearchResult:
    record: MemoryRecord
    score: float = 0.0


class MemoryProvider(Protocol):
    name: str

    def search(self, query: str, *, project_id: str, limit: int = 10) -> list[MemorySearchResult]:
        ...

    def write(self, record: MemoryRecord) -> MemoryRecord:
        ...

    def delete(self, record_id: str, *, project_id: str) -> bool:
        ...

    def close(self) -> None:
        ...
