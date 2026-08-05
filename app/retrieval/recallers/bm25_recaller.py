"""BM25/FTS sparse recall using PostgreSQL full-text search with pg_jieba.

Delegates keyword-based retrieval to PostgreSQL's native tsvector/tsquery
with jieba Chinese word segmentation.
"""
import logging
from uuid import UUID
from app.models.response import RecallResult
from app.storage.postgres_store import pg_store

logger = logging.getLogger(__name__)


class BM25Recaller:
    """BM25-equivalent recall using PostgreSQL full-text search."""

    async def recall(
        self,
        query: str,
        top_k: int = 20,
        doc_id: str | None = None,
        tenant_id: str | None = None,
        kb_ids: list[str] | None = None,
    ) -> list[RecallResult]:
        """Recall chunks using PostgreSQL FTS (pg_jieba)."""
        doc_uuid = UUID(doc_id) if doc_id else None
        tenant_uuid = UUID(tenant_id) if tenant_id else None
        kb_uuids = [UUID(k) for k in kb_ids] if kb_ids else None
        rows = await pg_store.fts_search(query, top_k=top_k, doc_id=doc_uuid, tenant_id=tenant_uuid, kb_ids=kb_uuids)

        if not rows:
            return []

        max_score = rows[0]["score"] if rows[0]["score"] > 0 else 1.0

        results = []
        for row in rows:
            results.append(RecallResult(
                chunk_id=str(row["chunk_id"]),
                text=row["text"],
                score=row["score"] / max_score,
                doc_id=str(row["doc_id"]),
                page_range=row.get("page_range") or [],
                heading_hierarchy=row.get("heading_hierarchy") or [],
                source="bm25",
            ))

        return results


bm25_recaller = BM25Recaller()
