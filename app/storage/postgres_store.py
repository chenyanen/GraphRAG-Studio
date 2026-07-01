import json
import logging
import asyncpg
from uuid import UUID
from datetime import datetime
from app.config import settings
from app.models.document import Document, DocumentCreate, DocumentStatus
from app.models.chunk import ChunkCreate

logger = logging.getLogger(__name__)


class PostgresStore:
    def __init__(self):
        self.pool: asyncpg.Pool | None = None

    async def connect(self):
        self.pool = await asyncpg.create_pool(
            host=settings.pg_host,
            port=settings.pg_port,
            user=settings.pg_user,
            password=settings.pg_password,
            database=settings.pg_db,
            min_size=2,
            max_size=10,
        )

    async def disconnect(self):
        if self.pool:
            await self.pool.close()

    # ── Documents ──

    async def create_document(self, doc: DocumentCreate) -> UUID:
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(
                """INSERT INTO documents (title, file_name, file_type, file_size, file_path, parse_method)
                   VALUES ($1, $2, $3, $4, $5, $6)
                   RETURNING id""",
                doc.title, doc.file_name, doc.file_type,
                doc.file_size, doc.file_path, doc.parse_method.value,
            )
            return row["id"]

    async def get_document(self, doc_id: UUID) -> dict | None:
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT * FROM documents WHERE id = $1", doc_id
            )
            return dict(row) if row else None

    async def list_documents(self, limit: int = 50, offset: int = 0) -> list[dict]:
        async with self.pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT * FROM documents ORDER BY created_at DESC LIMIT $1 OFFSET $2",
                limit, offset,
            )
            return [dict(r) for r in rows]

    async def update_document_status(self, doc_id: UUID, status: DocumentStatus, chunk_count: int = 0):
        async with self.pool.acquire() as conn:
            if status == DocumentStatus.INDEXED:
                await conn.execute(
                    """UPDATE documents SET status = $1, chunk_count = $2,
                       indexed_at = $3, updated_at = $3 WHERE id = $4""",
                    status.value, chunk_count, datetime.now(), doc_id,
                )
            else:
                await conn.execute(
                    "UPDATE documents SET status = $1, updated_at = $2 WHERE id = $3",
                    status.value, datetime.now(), doc_id,
                )

    async def update_document(self, doc_id: UUID, title: str | None = None, metadata: dict | None = None):
        async with self.pool.acquire() as conn:
            if title is not None:
                await conn.execute(
                    "UPDATE documents SET title = $1, updated_at = $2 WHERE id = $3",
                    title, datetime.now(), doc_id,
                )
            if metadata is not None:
                await conn.execute(
                    "UPDATE documents SET metadata = $1::jsonb, updated_at = $2 WHERE id = $3",
                    json.dumps(metadata), datetime.now(), doc_id,
                )

    async def search_documents(
        self, q: str = "", status: str = "", file_type: str = "",
        sort_by: str = "created_at", order: str = "desc",
        limit: int = 50, offset: int = 0,
    ) -> tuple[list[dict], int]:
        async with self.pool.acquire() as conn:
            conditions = []
            params: list = []
            idx = 1

            if q:
                conditions.append(f"(title ILIKE ${idx} OR file_name ILIKE ${idx})")
                params.append(f"%{q}%")
                idx += 1
            if status:
                conditions.append(f"status = ${idx}")
                params.append(status)
                idx += 1
            if file_type:
                conditions.append(f"file_type = ${idx}")
                params.append(file_type)
                idx += 1

            where = f"WHERE {' AND '.join(conditions)}" if conditions else ""

            valid_sort = {"created_at", "title", "file_name", "file_size", "chunk_count"}
            if sort_by not in valid_sort:
                sort_by = "created_at"
            order_dir = "DESC" if order.lower() == "desc" else "ASC"

            # Count total
            count_row = await conn.fetchrow(
                f"SELECT COUNT(*) FROM documents {where}", *params
            )
            total = count_row[0] if count_row else 0

            # Fetch page
            rows = await conn.fetch(
                f"SELECT * FROM documents {where} ORDER BY {sort_by} {order_dir} LIMIT ${idx} OFFSET ${idx+1}",
                *params, limit, offset,
            )
            return [dict(r) for r in rows], total

    async def get_document_stats(self, doc_id: UUID) -> dict:
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(
                """SELECT
                     COUNT(c.id) AS chunk_count,
                     COALESCE(SUM(c.token_count), 0) AS total_tokens,
                     COALESCE(AVG(c.token_count), 0)::int AS avg_tokens_per_chunk,
                     COALESCE(MIN(c.token_count), 0) AS min_tokens,
                     COALESCE(MAX(c.token_count), 0) AS max_tokens
                   FROM chunks c WHERE c.doc_id = $1""",
                doc_id,
            )
            stats = dict(row) if row else {}
            # Get split strategies used
            strat_rows = await conn.fetch(
                """SELECT split_strategy, COUNT(*) AS cnt
                   FROM chunks WHERE doc_id = $1 GROUP BY split_strategy""",
                doc_id,
            )
            stats["strategies"] = [dict(r) for r in strat_rows]
            return stats

    async def delete_document(self, doc_id: UUID):
        async with self.pool.acquire() as conn:
            await conn.execute("DELETE FROM documents WHERE id = $1", doc_id)

    async def reset_stuck_documents(self, status: str):
        """Reset documents stuck in a transient status back to 'indexed'."""
        async with self.pool.acquire() as conn:
            result = await conn.execute(
                "UPDATE documents SET status = 'indexed', updated_at = $1 WHERE status = $2",
                datetime.now(), status,
            )
            count = int(result.split()[-1]) if result else 0
            if count:
                logger.info(f"Reset {count} stuck documents from '{status}' -> 'indexed'")

    # ── Chunks ──

    async def insert_chunks(self, chunks: list[ChunkCreate]) -> list[UUID]:
        async with self.pool.acquire() as conn:
            ids = []
            for chunk in chunks:
                row = await conn.fetchrow(
                    """INSERT INTO chunks (doc_id, chunk_index, text, token_count, split_strategy,
                       heading_hierarchy, page_range, block_types, metadata)
                       VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9::jsonb)
                       RETURNING id""",
                    chunk.doc_id, chunk.chunk_index, chunk.text, chunk.token_count,
                    chunk.split_strategy, chunk.heading_hierarchy, chunk.page_range,
                    chunk.block_types, json.dumps(chunk.metadata),
                )
                ids.append(row["id"])
            return ids

    async def get_chunks_by_doc(self, doc_id: UUID) -> list[dict]:
        async with self.pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT * FROM chunks WHERE doc_id = $1 ORDER BY chunk_index", doc_id
            )
            return [dict(r) for r in rows]

    async def get_chunk(self, chunk_id: UUID) -> dict | None:
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow("SELECT * FROM chunks WHERE id = $1", chunk_id)
            return dict(row) if row else None

    async def delete_chunks_by_doc(self, doc_id: UUID):
        async with self.pool.acquire() as conn:
            await conn.execute("DELETE FROM chunks WHERE doc_id = $1", doc_id)

    # ── Chat Sessions ──

    async def create_session(self, title: str = "新对话") -> dict:
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(
                """INSERT INTO chat_sessions (title) VALUES ($1)
                   RETURNING id, title, created_at, updated_at""",
                title,
            )
            return dict(row)

    async def get_session(self, session_id: UUID) -> dict | None:
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT * FROM chat_sessions WHERE id = $1", session_id
            )
            return dict(row) if row else None

    async def list_sessions(self, limit: int = 50, offset: int = 0) -> list[dict]:
        async with self.pool.acquire() as conn:
            rows = await conn.fetch(
                """SELECT s.*, COUNT(m.id) as message_count
                   FROM chat_sessions s
                   LEFT JOIN chat_messages m ON m.session_id = s.id
                   GROUP BY s.id
                   ORDER BY s.updated_at DESC
                   LIMIT $1 OFFSET $2""",
                limit, offset,
            )
            return [dict(r) for r in rows]

    async def update_session_title(self, session_id: UUID, title: str):
        async with self.pool.acquire() as conn:
            await conn.execute(
                "UPDATE chat_sessions SET title = $1, updated_at = NOW() WHERE id = $2",
                title, session_id,
            )

    async def update_session_time(self, session_id: UUID):
        async with self.pool.acquire() as conn:
            await conn.execute(
                "UPDATE chat_sessions SET updated_at = NOW() WHERE id = $1",
                session_id,
            )

    async def delete_session(self, session_id: UUID):
        async with self.pool.acquire() as conn:
            await conn.execute("DELETE FROM chat_sessions WHERE id = $1", session_id)

    # ── Chat Messages ──

    async def create_message(
        self, session_id: UUID, role: str, content: str,
        sources: list | None = None, timings: dict | None = None,
    ) -> dict:
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(
                """INSERT INTO chat_messages (session_id, role, content, sources, timings)
                   VALUES ($1, $2, $3, $4::jsonb, $5::jsonb)
                   RETURNING id, session_id, role, content, sources, timings, created_at""",
                session_id, role, content,
                json.dumps(sources or []),
                json.dumps(timings or {}),
            )
            return dict(row)

    async def get_messages_by_session(self, session_id: UUID) -> list[dict]:
        async with self.pool.acquire() as conn:
            rows = await conn.fetch(
                """SELECT * FROM chat_messages
                   WHERE session_id = $1 ORDER BY created_at""",
                session_id,
            )
            return [dict(r) for r in rows]

    async def delete_messages_by_session(self, session_id: UUID):
        async with self.pool.acquire() as conn:
            await conn.execute("DELETE FROM chat_messages WHERE session_id = $1", session_id)


pg_store = PostgresStore()
