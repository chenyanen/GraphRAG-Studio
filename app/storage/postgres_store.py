import json
import logging
import secrets
import asyncpg
from uuid import UUID
from datetime import datetime
from app.config import settings
from app.models.document import Document, DocumentCreate, DocumentStatus
from app.models.chunk import ChunkCreate
from app.auth.password import hash_password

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

    # ── Tenants ──

    async def create_tenant(self, name: str, display_name: str) -> dict:
        api_key = "tk_" + secrets.token_hex(24)
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(
                """INSERT INTO tenants (name, display_name, api_key)
                   VALUES ($1, $2, $3)
                   RETURNING id, name, display_name, api_key, status, created_at""",
                name, display_name, api_key,
            )
            return dict(row)

    async def get_tenant(self, tenant_id: UUID) -> dict | None:
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow("SELECT * FROM tenants WHERE id = $1", tenant_id)
            return dict(row) if row else None

    async def get_tenant_by_api_key(self, api_key: str) -> dict | None:
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow("SELECT * FROM tenants WHERE api_key = $1", api_key)
            return dict(row) if row else None

    async def list_tenants(self) -> list[dict]:
        async with self.pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT id, name, display_name, status, created_at FROM tenants ORDER BY created_at DESC"
            )
            return [dict(r) for r in rows]

    async def update_tenant(self, tenant_id: UUID, **kwargs) -> dict | None:
        sets = []
        params = []
        idx = 1
        for key in ("display_name", "status"):
            if key in kwargs:
                sets.append(f"{key} = ${idx}")
                params.append(kwargs[key])
                idx += 1
        if not sets:
            return await self.get_tenant(tenant_id)
        sets.append(f"updated_at = ${idx}")
        params.append(datetime.now())
        idx += 1
        params.append(tenant_id)
        async with self.pool.acquire() as conn:
            await conn.execute(
                f"UPDATE tenants SET {', '.join(sets)} WHERE id = ${idx}", *params
            )
        return await self.get_tenant(tenant_id)

    async def reset_api_key(self, tenant_id: UUID) -> str:
        api_key = "tk_" + secrets.token_hex(24)
        async with self.pool.acquire() as conn:
            await conn.execute(
                "UPDATE tenants SET api_key = $1, updated_at = $2 WHERE id = $3",
                api_key, datetime.now(), tenant_id,
            )
        return api_key

    # ── Users ──

    async def create_user(self, tenant_id: UUID, username: str, password: str, role: str = "viewer") -> dict:
        pw_hash = hash_password(password)
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(
                """INSERT INTO users (tenant_id, username, password_hash, role)
                   VALUES ($1, $2, $3, $4)
                   RETURNING id, tenant_id, username, role, status, created_at""",
                tenant_id, username, pw_hash, role,
            )
            return dict(row)

    async def get_user_by_username(self, tenant_id: UUID, username: str) -> dict | None:
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT * FROM users WHERE tenant_id = $1 AND username = $2",
                tenant_id, username,
            )
            return dict(row) if row else None

    async def get_user_by_id(self, user_id: UUID) -> dict | None:
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow("SELECT * FROM users WHERE id = $1", user_id)
            return dict(row) if row else None

    async def list_users(self, tenant_id: UUID) -> list[dict]:
        async with self.pool.acquire() as conn:
            rows = await conn.fetch(
                """SELECT id, tenant_id, username, role, status, created_at
                   FROM users WHERE tenant_id = $1 ORDER BY created_at""",
                tenant_id,
            )
            return [dict(r) for r in rows]

    async def update_user(self, user_id: UUID, **kwargs) -> dict | None:
        sets = []
        params = []
        idx = 1
        for key in ("role", "status"):
            if key in kwargs:
                sets.append(f"{key} = ${idx}")
                params.append(kwargs[key])
                idx += 1
        if "password" in kwargs:
            sets.append(f"password_hash = ${idx}")
            params.append(hash_password(kwargs["password"]))
            idx += 1
        if not sets:
            return await self.get_user_by_id(user_id)
        sets.append(f"updated_at = ${idx}")
        params.append(datetime.now())
        idx += 1
        params.append(user_id)
        async with self.pool.acquire() as conn:
            await conn.execute(
                f"UPDATE users SET {', '.join(sets)} WHERE id = ${idx}", *params
            )
        return await self.get_user_by_id(user_id)

    async def delete_user(self, user_id: UUID):
        async with self.pool.acquire() as conn:
            await conn.execute("DELETE FROM users WHERE id = $1", user_id)

    # ── Documents ──

    async def create_document(self, doc: DocumentCreate, tenant_id: UUID | None = None, kb_id: UUID | None = None) -> UUID:
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(
                """INSERT INTO documents (title, file_name, file_type, file_size, file_path, parse_method, tenant_id, kb_id)
                   VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
                   RETURNING id""",
                doc.title, doc.file_name, doc.file_type,
                doc.file_size, doc.file_path, doc.parse_method.value, tenant_id, kb_id,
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
        tenant_id: UUID | None = None,
    ) -> tuple[list[dict], int]:
        async with self.pool.acquire() as conn:
            conditions = []
            params: list = []
            idx = 1

            if tenant_id:
                conditions.append(f"tenant_id = ${idx}")
                params.append(tenant_id)
                idx += 1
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

    async def fts_search(
        self, query: str, top_k: int = 20, doc_id: UUID | None = None,
        tenant_id: UUID | None = None,
    ) -> list[dict]:
        """Full-text search using pg_jieba tsvector."""
        if not self.pool or not query.strip():
            return []
        async with self.pool.acquire() as conn:
            if doc_id:
                rows = await conn.fetch(
                    """SELECT c.id AS chunk_id, c.doc_id, c.text, c.page_range, c.heading_hierarchy,
                              ts_rank_cd(c.tsv, q) AS score
                       FROM chunks c, plainto_tsquery('jiebacfg', $1::text) q
                       WHERE c.tsv @@ q AND c.doc_id = $2
                       ORDER BY score DESC LIMIT $3""",
                    query, doc_id, top_k,
                )
            elif tenant_id:
                rows = await conn.fetch(
                    """SELECT c.id AS chunk_id, c.doc_id, c.text, c.page_range, c.heading_hierarchy,
                              ts_rank_cd(c.tsv, q) AS score
                       FROM chunks c
                       JOIN documents d ON d.id = c.doc_id
                       , plainto_tsquery('jiebacfg', $1::text) q
                       WHERE c.tsv @@ q AND d.tenant_id = $2
                       ORDER BY score DESC LIMIT $3""",
                    query, tenant_id, top_k,
                )
            else:
                rows = await conn.fetch(
                    """SELECT id AS chunk_id, doc_id, text, page_range, heading_hierarchy,
                              ts_rank_cd(tsv, query) AS score
                       FROM chunks, plainto_tsquery('jiebacfg', $1::text) query
                       WHERE tsv @@ query
                       ORDER BY score DESC LIMIT $2""",
                    query, top_k,
                )
            return [dict(r) for r in rows]

    async def delete_chunks_by_doc(self, doc_id: UUID):
        async with self.pool.acquire() as conn:
            await conn.execute("DELETE FROM chunks WHERE doc_id = $1", doc_id)

    # ── Chat Sessions ──

    async def create_session(self, title: str = "新对话", tenant_id: UUID | None = None, kb_id: UUID | None = None) -> dict:
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(
                """INSERT INTO chat_sessions (title, tenant_id, kb_id) VALUES ($1, $2, $3)
                   RETURNING id, title, created_at, updated_at""",
                title, tenant_id, kb_id,
            )
            return dict(row)

    async def get_session(self, session_id: UUID) -> dict | None:
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT * FROM chat_sessions WHERE id = $1", session_id
            )
            return dict(row) if row else None

    async def list_sessions(self, limit: int = 50, offset: int = 0, tenant_id: UUID | None = None) -> list[dict]:
        async with self.pool.acquire() as conn:
            if tenant_id:
                rows = await conn.fetch(
                    """SELECT s.*, COUNT(m.id) as message_count
                       FROM chat_sessions s
                       LEFT JOIN chat_messages m ON m.session_id = s.id
                       WHERE s.tenant_id = $1
                       GROUP BY s.id
                       ORDER BY s.updated_at DESC
                       LIMIT $2 OFFSET $3""",
                    tenant_id, limit, offset,
                )
            else:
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

    async def update_session_summary(self, session_id: UUID, summary: str):
        async with self.pool.acquire() as conn:
            await conn.execute(
                "UPDATE chat_sessions SET summary = $1, updated_at = NOW() WHERE id = $2",
                summary, session_id,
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

    # ── Knowledge Bases ──

    async def create_kb(self, tenant_id: UUID, owner_id: UUID, name: str, description: str = "", visibility: str = "private") -> dict:
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(
                """INSERT INTO knowledge_bases (tenant_id, owner_id, name, description, visibility)
                   VALUES ($1, $2, $3, $4, $5) RETURNING *""",
                tenant_id, owner_id, name, description, visibility,
            )
            return dict(row)

    async def get_kb(self, kb_id: UUID) -> dict | None:
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow("SELECT * FROM knowledge_bases WHERE id = $1", kb_id)
            return dict(row) if row else None

    async def list_kbs(self, tenant_id: UUID) -> list[dict]:
        async with self.pool.acquire() as conn:
            rows = await conn.fetch(
                """SELECT kb.*, u.username AS owner_name,
                          (SELECT COUNT(*) FROM kb_members WHERE kb_id = kb.id) AS member_count,
                          (SELECT COUNT(*) FROM documents WHERE kb_id = kb.id) AS doc_count
                   FROM knowledge_bases kb
                   JOIN users u ON u.id = kb.owner_id
                   WHERE kb.tenant_id = $1
                   ORDER BY kb.visibility, kb.created_at DESC""",
                tenant_id,
            )
            return [dict(r) for r in rows]

    async def update_kb(self, kb_id: UUID, name: str | None = None, description: str | None = None, visibility: str | None = None):
        async with self.pool.acquire() as conn:
            updates = ["updated_at = NOW()"]
            params: list = []
            idx = 1
            if name is not None:
                updates.append(f"name = ${idx}")
                params.append(name)
                idx += 1
            if description is not None:
                updates.append(f"description = ${idx}")
                params.append(description)
                idx += 1
            if visibility is not None:
                updates.append(f"visibility = ${idx}")
                params.append(visibility)
                idx += 1
            params.append(kb_id)
            await conn.execute(
                f"UPDATE knowledge_bases SET {', '.join(updates)} WHERE id = ${idx}",
                *params,
            )

    async def delete_kb(self, kb_id: UUID):
        async with self.pool.acquire() as conn:
            await conn.execute("DELETE FROM knowledge_bases WHERE id = $1", kb_id)

    async def transfer_kb_ownership(self, kb_id: UUID, new_owner_id: UUID):
        async with self.pool.acquire() as conn:
            await conn.execute(
                "UPDATE knowledge_bases SET owner_id = $1, updated_at = NOW() WHERE id = $2",
                new_owner_id, kb_id,
            )

    # ── KB Members ──

    async def add_kb_member(self, kb_id: UUID, user_id: UUID, role: str, granted_by: UUID):
        async with self.pool.acquire() as conn:
            await conn.execute(
                """INSERT INTO kb_members (kb_id, user_id, role, granted_by)
                   VALUES ($1, $2, $3, $4)
                   ON CONFLICT (kb_id, user_id) DO UPDATE SET role = $3, granted_by = $4""",
                kb_id, user_id, role, granted_by,
            )

    async def get_kb_member(self, kb_id: UUID, user_id: UUID) -> dict | None:
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT * FROM kb_members WHERE kb_id = $1 AND user_id = $2",
                kb_id, user_id,
            )
            return dict(row) if row else None

    async def list_kb_members(self, kb_id: UUID) -> list[dict]:
        async with self.pool.acquire() as conn:
            rows = await conn.fetch(
                """SELECT m.*, u.username, g.username AS granted_by_name
                   FROM kb_members m
                   JOIN users u ON u.id = m.user_id
                   JOIN users g ON g.id = m.granted_by
                   WHERE m.kb_id = $1
                   ORDER BY m.created_at""",
                kb_id,
            )
            return [dict(r) for r in rows]

    async def update_kb_member(self, kb_id: UUID, user_id: UUID, role: str):
        async with self.pool.acquire() as conn:
            await conn.execute(
                "UPDATE kb_members SET role = $1 WHERE kb_id = $2 AND user_id = $3",
                role, kb_id, user_id,
            )

    async def remove_kb_member(self, kb_id: UUID, user_id: UUID):
        async with self.pool.acquire() as conn:
            await conn.execute(
                "DELETE FROM kb_members WHERE kb_id = $1 AND user_id = $2",
                kb_id, user_id,
            )

    async def get_accessible_kb_ids(self, user_id: UUID, tenant_id: UUID, tenant_role: str) -> list[UUID]:
        """Get all knowledge base IDs the user can access."""
        async with self.pool.acquire() as conn:
            # Admin sees all KBs in their tenant
            if tenant_role == "admin":
                rows = await conn.fetch(
                    "SELECT id FROM knowledge_bases WHERE tenant_id = $1", tenant_id,
                )
                return [r["id"] for r in rows]

            rows = await conn.fetch(
                """SELECT id FROM knowledge_bases
                   WHERE tenant_id = $1 AND (
                     visibility = 'shared'
                     OR owner_id = $2
                     OR id IN (SELECT kb_id FROM kb_members WHERE user_id = $2)
                   )""",
                tenant_id, user_id,
            )
            return [r["id"] for r in rows]

    # ── Modified queries with kb_ids filter ──

    async def search_documents(
        self, q: str = "", status: str = "", file_type: str = "",
        sort_by: str = "created_at", order: str = "desc",
        limit: int = 50, offset: int = 0,
        tenant_id: UUID | None = None,
        kb_ids: list[UUID] | None = None,
    ) -> tuple[list[dict], int]:
        async with self.pool.acquire() as conn:
            conditions = []
            params: list = []
            idx = 1

            if tenant_id:
                conditions.append(f"tenant_id = ${idx}")
                params.append(tenant_id)
                idx += 1

            if kb_ids is not None:
                conditions.append(f"kb_id = ANY(${idx})")
                params.append(kb_ids)
                idx += 1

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

            where = " AND ".join(conditions) if conditions else "TRUE"
            allowed_sorts = {"created_at", "title", "file_size", "chunk_count", "updated_at"}
            sort_col = sort_by if sort_by in allowed_sorts else "created_at"
            sort_dir = "DESC" if order.lower() == "desc" else "ASC"

            count_row = await conn.fetchrow(f"SELECT COUNT(*) FROM documents WHERE {where}", *params)
            total = count_row["count"]

            rows = await conn.fetch(
                f"SELECT * FROM documents WHERE {where} ORDER BY {sort_col} {sort_dir} LIMIT ${idx} OFFSET ${idx+1}",
                *params, limit, offset,
            )
            return [dict(r) for r in rows], total

    async def fts_search(
        self, query: str, top_k: int = 20, doc_id: UUID | None = None,
        tenant_id: UUID | None = None,
        kb_ids: list[UUID] | None = None,
    ) -> list[dict]:
        """Full-text search using pg_jieba tsvector."""
        if not self.pool or not query.strip():
            return []
        async with self.pool.acquire() as conn:
            if doc_id:
                rows = await conn.fetch(
                    """SELECT c.id AS chunk_id, c.doc_id, c.text, c.page_range, c.heading_hierarchy,
                              ts_rank_cd(c.tsv, q) AS score
                       FROM chunks c, plainto_tsquery('jiebacfg', $1::text) q
                       WHERE c.tsv @@ q AND c.doc_id = $2
                       ORDER BY score DESC LIMIT $3""",
                    query, doc_id, top_k,
                )
            elif kb_ids:
                rows = await conn.fetch(
                    """SELECT c.id AS chunk_id, c.doc_id, c.text, c.page_range, c.heading_hierarchy,
                              ts_rank_cd(c.tsv, q) AS score
                       FROM chunks c
                       JOIN documents d ON d.id = c.doc_id
                       , plainto_tsquery('jiebacfg', $1::text) q
                       WHERE c.tsv @@ q AND d.kb_id = ANY($2)
                       ORDER BY score DESC LIMIT $3""",
                    query, kb_ids, top_k,
                )
            elif tenant_id:
                rows = await conn.fetch(
                    """SELECT c.id AS chunk_id, c.doc_id, c.text, c.page_range, c.heading_hierarchy,
                              ts_rank_cd(c.tsv, q) AS score
                       FROM chunks c
                       JOIN documents d ON d.id = c.doc_id
                       , plainto_tsquery('jiebacfg', $1::text) q
                       WHERE c.tsv @@ q AND d.tenant_id = $2
                       ORDER BY score DESC LIMIT $3""",
                    query, tenant_id, top_k,
                )
            else:
                rows = await conn.fetch(
                    """SELECT id AS chunk_id, doc_id, text, page_range, heading_hierarchy,
                              ts_rank_cd(tsv, query) AS score
                       FROM chunks, plainto_tsquery('jiebacfg', $1::text) query
                       WHERE tsv @@ query
                       ORDER BY score DESC LIMIT $2""",
                    query, top_k,
                )
            return [dict(r) for r in rows]

    async def list_sessions(self, limit: int = 50, offset: int = 0, tenant_id: UUID | None = None, kb_ids: list[UUID] | None = None) -> list[dict]:
        async with self.pool.acquire() as conn:
            conditions = []
            params: list = []
            idx = 1
            if tenant_id:
                conditions.append(f"s.tenant_id = ${idx}")
                params.append(tenant_id)
                idx += 1
            if kb_ids is not None:
                conditions.append(f"s.kb_id = ANY(${idx})")
                params.append(kb_ids)
                idx += 1
            where = " AND ".join(conditions) if conditions else "TRUE"
            rows = await conn.fetch(
                f"""SELECT s.*, COUNT(m.id) AS message_count
                    FROM chat_sessions s
                    LEFT JOIN chat_messages m ON m.session_id = s.id
                    WHERE {where}
                    GROUP BY s.id
                    ORDER BY s.updated_at DESC
                    LIMIT ${idx} OFFSET ${idx+1}""",
                *params, limit, offset,
            )
            return [dict(r) for r in rows]


pg_store = PostgresStore()
