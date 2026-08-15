"""
store.py — SQLite-backed memory store with a human-memory-inspired retention model.

Design goal
-----------
Most "AI memory" tools are append-only key/value stores: everything you ever
write stays forever at equal weight, and recall degrades into keyword grep
over an ever-growing pile. Synapse instead scores every memory with a
*retention* value in (0, 1], modeled loosely on the Ebbinghaus forgetting
curve:

    retention = exp(-days_since_last_access / (strength * DECAY_TAU_DAYS))
    strength  = 1 + access_count * importance

- A memory's strength grows every time it is *recalled* (not just written),
  the same way spaced repetition reinforces what you actually use.
- A memory nobody has touched in a long time fades toward zero. Recall
  ranking blends full-text relevance with retention, so stale, unused
  memories quietly stop surfacing instead of permanently cluttering results.
- Nothing is force-deleted by the decay model. `consolidate()` only
  *archives* memories below a retention threshold; `forget()` is the only
  hard delete, and it is always explicit.

Everything here is stdlib-only (sqlite3), so the whole project runs with
zero external dependencies.
"""

from __future__ import annotations

import math
import sqlite3
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from .matching import expand_query_terms
from .semantic import tfidf_similarities

DEFAULT_DECAY_TAU_DAYS = 7.0
DEFAULT_DB_PATH = Path.home() / ".synapse-mcp" / "memory.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS memories (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    content         TEXT NOT NULL,
    tags            TEXT NOT NULL DEFAULT '',
    importance      REAL NOT NULL DEFAULT 1.0,
    created_at      REAL NOT NULL,
    last_accessed_at REAL NOT NULL,
    access_count    INTEGER NOT NULL DEFAULT 0,
    archived        INTEGER NOT NULL DEFAULT 0
);

CREATE VIRTUAL TABLE IF NOT EXISTS memories_fts USING fts5(
    content, tags, content='memories', content_rowid='id'
);

CREATE TRIGGER IF NOT EXISTS memories_ai AFTER INSERT ON memories BEGIN
    INSERT INTO memories_fts(rowid, content, tags) VALUES (new.id, new.content, new.tags);
END;

CREATE TRIGGER IF NOT EXISTS memories_ad AFTER DELETE ON memories BEGIN
    INSERT INTO memories_fts(memories_fts, rowid, content, tags) VALUES ('delete', old.id, old.content, old.tags);
END;

CREATE TRIGGER IF NOT EXISTS memories_au AFTER UPDATE ON memories BEGIN
    INSERT INTO memories_fts(memories_fts, rowid, content, tags) VALUES ('delete', old.id, old.content, old.tags);
    INSERT INTO memories_fts(rowid, content, tags) VALUES (new.id, new.content, new.tags);
END;
"""


@dataclass
class Memory:
    id: int
    content: str
    tags: list[str]
    importance: float
    created_at: float
    last_accessed_at: float
    access_count: int
    archived: bool
    retention: float = field(default=1.0)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "content": self.content,
            "tags": self.tags,
            "importance": self.importance,
            "created_at": self.created_at,
            "last_accessed_at": self.last_accessed_at,
            "access_count": self.access_count,
            "archived": self.archived,
            "retention": round(self.retention, 4),
        }


def _retention(last_accessed_at: float, access_count: int, importance: float,
                now: Optional[float] = None, tau_days: float = DEFAULT_DECAY_TAU_DAYS) -> float:
    now = time.time() if now is None else now
    days_since = max(0.0, (now - last_accessed_at) / 86400.0)
    strength = 1.0 + access_count * importance
    return math.exp(-days_since / (strength * tau_days))


def _row_to_memory(row: sqlite3.Row, now: Optional[float] = None,
                    tau_days: float = DEFAULT_DECAY_TAU_DAYS) -> Memory:
    tags = [t for t in row["tags"].split(",") if t]
    retention = _retention(row["last_accessed_at"], row["access_count"], row["importance"], now, tau_days)
    return Memory(
        id=row["id"], content=row["content"], tags=tags, importance=row["importance"],
        created_at=row["created_at"], last_accessed_at=row["last_accessed_at"],
        access_count=row["access_count"], archived=bool(row["archived"]), retention=retention,
    )


class MemoryStore:
    """A single connection wrapper around one SQLite memory database."""

    def __init__(self, db_path: Path | str = DEFAULT_DB_PATH, tau_days: float = DEFAULT_DECAY_TAU_DAYS):
        self.db_path = Path(db_path)
        self.tau_days = tau_days
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.db_path))
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    def __enter__(self) -> "MemoryStore":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # -- writes ----------------------------------------------------------

    def remember(self, content: str, tags: Optional[list[str]] = None, importance: float = 1.0) -> Memory:
        if not content or not content.strip():
            raise ValueError("content must not be empty")
        importance = max(0.1, min(5.0, importance))
        now = time.time()
        tag_str = ",".join(sorted(set(t.strip() for t in (tags or []) if t.strip())))
        cur = self.conn.execute(
            "INSERT INTO memories (content, tags, importance, created_at, last_accessed_at, access_count) "
            "VALUES (?, ?, ?, ?, ?, 0)",
            (content.strip(), tag_str, importance, now, now),
        )
        self.conn.commit()
        return self.get(cur.lastrowid)

    def forget(self, memory_id: int) -> bool:
        cur = self.conn.execute("DELETE FROM memories WHERE id = ?", (memory_id,))
        self.conn.commit()
        return cur.rowcount > 0

    # -- reads -------------------------------------------------------------

    def get(self, memory_id: int) -> Optional[Memory]:
        row = self.conn.execute("SELECT * FROM memories WHERE id = ?", (memory_id,)).fetchone()
        return _row_to_memory(row, tau_days=self.tau_days) if row else None

    def recall(self, query: str, limit: int = 5, include_archived: bool = False,
               reinforce: bool = True) -> list[Memory]:
        """Rank candidates by a blend of three signals and return the top `limit`.

        1. FTS5 full-text relevance (via the expanded query -- stems,
           synonyms, prefixes; see matching.py).
        2. TF-IDF cosine similarity (see semantic.py) -- weights distinctive
           terms over common ones, and catches partial multi-term overlap
           that FTS's OR-matching can under-rank.
        3. Retention -- see module docstring.

        Recalling a memory reinforces it (bumps access_count, resets the decay
        clock) unless reinforce=False, mirroring how retrieval practice
        strengthens human memory rather than just reading it passively.
        """
        archived_clause = "" if include_archived else " AND m.archived = 0"

        fts_rows = self.conn.execute(
            "SELECT m.id, bm25(memories_fts) AS rank FROM memories_fts "
            "JOIN memories m ON m.id = memories_fts.rowid "
            f"WHERE memories_fts MATCH ?{archived_clause} ORDER BY rank LIMIT ?",
            (_fts_query(query), max(limit * 4, limit)),
        ).fetchall()
        # bm25 in sqlite is "lower (more negative) is better"; fold into 0..1
        fts_scores = {row["id"]: 1.0 / (1.0 + max(0.0, row["rank"])) for row in fts_rows}

        scan_query = "SELECT id, content FROM memories" + ("" if include_archived else " WHERE archived = 0")
        documents = [(row["id"], row["content"]) for row in self.conn.execute(scan_query).fetchall()]
        tfidf_scores = tfidf_similarities(query, documents)

        candidate_ids = set(fts_scores) | set(tfidf_scores)
        now = time.time()
        scored: list[tuple[float, Memory]] = []
        for cid in candidate_ids:
            mem = self.get(cid)
            if mem is None:
                continue
            text_relevance = 0.5 * fts_scores.get(cid, 0.0) + 0.5 * tfidf_scores.get(cid, 0.0)
            blended = 0.65 * text_relevance + 0.35 * mem.retention
            scored.append((blended, mem))

        scored.sort(key=lambda pair: pair[0], reverse=True)
        top = [mem for _, mem in scored[:limit]]

        if reinforce:
            for mem in top:
                self._reinforce(mem.id, now)

        return top

    def list_memories(self, tag: Optional[str] = None, include_archived: bool = False,
                       limit: int = 50) -> list[Memory]:
        now = time.time()
        query = "SELECT * FROM memories WHERE 1=1"
        params: list = []
        if not include_archived:
            query += " AND archived = 0"
        if tag:
            query += " AND (',' || tags || ',') LIKE ?"
            params.append(f"%,{tag},%")
        query += " ORDER BY last_accessed_at DESC LIMIT ?"
        params.append(limit)
        rows = self.conn.execute(query, params).fetchall()
        return [_row_to_memory(r, now=now, tau_days=self.tau_days) for r in rows]

    def consolidate(self, threshold: float = 0.15) -> list[Memory]:
        """Archive memories whose retention has decayed below `threshold`.

        This is a soft delete: archived memories are excluded from recall and
        list_memories by default but remain in the database (and can still be
        fetched with include_archived=True) so consolidation is auditable and
        reversible via SQL if needed. Returns the memories just archived.
        """
        now = time.time()
        rows = self.conn.execute("SELECT * FROM memories WHERE archived = 0").fetchall()
        to_archive = []
        for row in rows:
            mem = _row_to_memory(row, now=now, tau_days=self.tau_days)
            if mem.retention < threshold:
                to_archive.append(mem)
        if to_archive:
            ids = [m.id for m in to_archive]
            self.conn.executemany("UPDATE memories SET archived = 1 WHERE id = ?", [(i,) for i in ids])
            self.conn.commit()
        return to_archive

    def stats(self) -> dict:
        now = time.time()
        rows = self.conn.execute("SELECT * FROM memories").fetchall()
        active = [_row_to_memory(r, now=now, tau_days=self.tau_days) for r in rows if not r["archived"]]
        archived_count = sum(1 for r in rows if r["archived"])
        tag_counts: dict[str, int] = {}
        for m in active:
            for t in m.tags:
                tag_counts[t] = tag_counts.get(t, 0) + 1
        avg_retention = sum(m.retention for m in active) / len(active) if active else 0.0
        most_reinforced = max(active, key=lambda m: m.access_count, default=None)
        return {
            "active_memories": len(active),
            "archived_memories": archived_count,
            "average_retention": round(avg_retention, 4),
            "top_tags": sorted(tag_counts.items(), key=lambda kv: -kv[1])[:10],
            "most_reinforced": most_reinforced.to_dict() if most_reinforced else None,
        }

    # -- internal ----------------------------------------------------------

    def _reinforce(self, memory_id: int, now: float) -> None:
        self.conn.execute(
            "UPDATE memories SET access_count = access_count + 1, last_accessed_at = ? WHERE id = ?",
            (now, memory_id),
        )
        self.conn.commit()


def _fts_query(raw: str) -> str:
    """Turn free text into a permissive FTS5 query: OR across an expanded
    term set (original words, stems, and curated synonyms/abbreviations --
    see matching.py), each queried as a prefix match.
    """
    raw_terms = [t for t in raw.strip().split() if t]
    if not raw_terms:
        return '""'
    expanded = expand_query_terms(raw_terms)
    cleaned = []
    for t in expanded:
        # Strip anything that isn't alnum/underscore: FTS5 treats characters
        # like " ' ( ) * as query syntax, and a stray one here would either
        # break the query or silently change what it matches.
        safe = "".join(ch for ch in t if ch.isalnum() or ch == "_")
        if safe:
            cleaned.append(f"{safe}*")
    return " OR ".join(cleaned) if cleaned else '""'
