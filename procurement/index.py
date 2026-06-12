"""SQLite FTS5 index over chunks (cap 4)."""

from __future__ import annotations

import shutil
import sqlite3
import tempfile
from pathlib import Path

KNOWLEDGE_DB_NAME = "knowledge.db"

CREATE_FTS_TABLE = """
CREATE VIRTUAL TABLE chunks_fts USING fts5(
    chunk_id UNINDEXED,
    doc_id UNINDEXED,
    source_path UNINDEXED,
    doc_type UNINDEXED,
    page UNINDEXED,
    order_id UNINDEXED,
    period UNINDEXED,
    text,
    tokenize='porter unicode61'
);
"""


def build_search_index(*, chunks: list[dict], index_dir: Path) -> Path:
    """Rebuild knowledge.db FTS index from chunk records."""
    index_dir.mkdir(parents=True, exist_ok=True)
    db_path = index_dir / KNOWLEDGE_DB_NAME
    if db_path.exists():
        db_path.unlink()

    with tempfile.TemporaryDirectory() as temp_dir:
        temp_db_path = Path(temp_dir) / KNOWLEDGE_DB_NAME
        connection = sqlite3.connect(temp_db_path)
        try:
            connection.execute("PRAGMA journal_mode=DELETE")
            connection.execute(CREATE_FTS_TABLE)
            connection.executemany(
                """
                INSERT INTO chunks_fts (
                    chunk_id, doc_id, source_path, doc_type, page, order_id, period, text
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        chunk["chunk_id"],
                        chunk["doc_id"],
                        chunk["source_path"],
                        chunk["doc_type"],
                        chunk.get("page"),
                        chunk.get("order_id"),
                        chunk.get("period"),
                        chunk["text"],
                    )
                    for chunk in chunks
                ],
            )
            connection.commit()
        finally:
            connection.close()
        shutil.move(str(temp_db_path), db_path)

    return db_path


def search_chunks(
    db_path: Path,
    query: str,
    *,
    doc_type: str | None = None,
    order_id: str | None = None,
    period: str | None = None,
    limit: int = 10,
) -> list[dict]:
    """Search indexed chunks with optional metadata filters."""
    connection = sqlite3.connect(db_path)
    connection.row_factory = sqlite3.Row
    try:
        clauses = ["chunks_fts MATCH ?"]
        params: list[object] = [query]
        if doc_type:
            clauses.append("doc_type = ?")
            params.append(doc_type)
        if order_id:
            clauses.append("order_id = ?")
            params.append(order_id)
        if period:
            clauses.append("period = ?")
            params.append(period)

        params.append(limit)
        sql = f"""
            SELECT
                chunk_id,
                doc_id,
                source_path,
                doc_type,
                page,
                order_id,
                period,
                snippet(chunks_fts, 7, '[', ']', '...', 20) AS snippet,
                bm25(chunks_fts) AS rank
            FROM chunks_fts
            WHERE {" AND ".join(clauses)}
            ORDER BY rank
            LIMIT ?
        """
        rows = connection.execute(sql, params).fetchall()
        return [dict(row) for row in rows]
    finally:
        connection.close()
