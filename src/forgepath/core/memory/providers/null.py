from __future__ import annotations

from .base import MemoryProvider, MemoryRecord, MemorySearchResult


class NullMemoryProvider:
    name = "none"

    def search(self, query: str, *, project_id: str, limit: int = 10) -> list[MemorySearchResult]:
        return []

    def write(self, record: MemoryRecord) -> MemoryRecord:
        raise PermissionError("Memory provider is disabled")

    def delete(self, record_id: str, *, project_id: str) -> bool:
        return False

    def close(self) -> None:
        return None
