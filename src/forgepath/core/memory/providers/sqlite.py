from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from pathlib import Path

from .base import MemoryRecord, MemorySearchResult


SCHEMA = """
CREATE TABLE IF NOT EXISTS memory_records (
  id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL,
  record_type TEXT NOT NULL DEFAULT '',
  summary TEXT NOT NULL DEFAULT '',
  content TEXT NOT NULL DEFAULT '',
  source TEXT NOT NULL DEFAULT '',
  metadata_json TEXT NOT NULL DEFAULT '{}',
  created_at REAL NOT NULL DEFAULT 0,
  updated_at REAL NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS memory_records_project_idx ON memory_records(project_id, updated_at DESC);
"""


class SqliteMemoryProvider:
    name = "sqlite"

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path).expanduser()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.executescript(SCHEMA)
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            try:
                self._conn.close()
            except Exception:
                pass

    def search(self, query: str, *, project_id: str, limit: int = 10) -> list[MemorySearchResult]:
        q = str(query or "").strip().lower()
        lim = max(0, int(limit))
        if lim == 0:
            return []
        like = f"%{q}%" if q else "%"
        sql = """
        SELECT id, project_id, record_type, summary, content, source, metadata_json, created_at, updated_at
        FROM memory_records
        WHERE project_id = ?
          AND (? = '%' OR lower(record_type) LIKE ? OR lower(summary) LIKE ? OR lower(content) LIKE ? OR lower(source) LIKE ?)
        ORDER BY updated_at DESC, created_at DESC
        LIMIT ?
        """
        with self._lock:
            rows = self._conn.execute(sql, (project_id, like, like, like, like, like, lim)).fetchall()
        out: list[MemorySearchResult] = []
        for row in rows:
            rec = self._row_to_record(row)
            score = self._score(q, rec)
            out.append(MemorySearchResult(record=rec, score=score))
        # simple relevance: score desc then updated desc
        out.sort(key=lambda r: (r.score, r.record.updated_at), reverse=True)
        return out[:lim]

    def write(self, record: MemoryRecord) -> MemoryRecord:
        now = time.time()
        rec = MemoryRecord(
            id=str(record.id or uuid.uuid4()),
            project_id=str(record.project_id),
            record_type=str(record.record_type or ""),
            summary=str(record.summary or ""),
            content=str(record.content or ""),
            source=str(record.source or ""),
            metadata=dict(record.metadata or {}),
            created_at=float(record.created_at or now),
            updated_at=float(now),
        )
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO memory_records (id, project_id, record_type, summary, content, source, metadata_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                  project_id=excluded.project_id,
                  record_type=excluded.record_type,
                  summary=excluded.summary,
                  content=excluded.content,
                  source=excluded.source,
                  metadata_json=excluded.metadata_json,
                  updated_at=excluded.updated_at
                """,
                (
                    rec.id,
                    rec.project_id,
                    rec.record_type,
                    rec.summary,
                    rec.content,
                    rec.source,
                    json.dumps(rec.metadata, ensure_ascii=False),
                    rec.created_at,
                    rec.updated_at,
                ),
            )
            self._conn.commit()
        return rec

    def delete(self, record_id: str, *, project_id: str) -> bool:
        with self._lock:
            cur = self._conn.execute(
                "DELETE FROM memory_records WHERE id = ? AND project_id = ?",
                (str(record_id), str(project_id)),
            )
            self._conn.commit()
            return cur.rowcount > 0

    @staticmethod
    def _row_to_record(row: sqlite3.Row) -> MemoryRecord:
        try:
            metadata = json.loads(row["metadata_json"] or "{}")
            if not isinstance(metadata, dict):
                metadata = {}
        except Exception:
            metadata = {}
        return MemoryRecord(
            id=str(row["id"]),
            project_id=str(row["project_id"]),
            record_type=str(row["record_type"] or ""),
            summary=str(row["summary"] or ""),
            content=str(row["content"] or ""),
            source=str(row["source"] or ""),
            metadata=metadata,
            created_at=float(row["created_at"] or 0.0),
            updated_at=float(row["updated_at"] or 0.0),
        )

    @staticmethod
    def _score(query: str, rec: MemoryRecord) -> float:
        if not query:
            return 0.0
        score = 0.0
        for field, weight in ((rec.record_type, 1.0), (rec.summary, 3.0), (rec.content, 2.0), (rec.source, 1.0)):
            text = str(field or "").lower()
            if query in text:
                score += weight
        return score
