"""Summary-based recall.

Retrieves chunks by matching query against chunk summaries.
Summaries are stored in chunk metadata and Qdrant payloads.
"""
from app.models.response import RecallResult
from app.storage.qdrant_store import qdrant_store
from app.llm.embedder import embedder


class SummaryRecaller:
    """Recall chunks by matching query against chunk summaries."""

    def recall(
        self,
        query: str,
        top_k: int = 10,
        doc_id: str | None = None,
        tenant_id: str | None = None,
    ) -> list[RecallResult]:
        """Recall chunks whose summaries match the query."""
        # Encode query
        query_vector = embedder.encode([query])[0]

        # Search Qdrant (summaries are stored in the same collection)
        results = qdrant_store.search(
            query_vector=query_vector,
            top_k=top_k,
            doc_id=doc_id,
            tenant_id=tenant_id,
        )

        # Convert to RecallResult
        recall_results = []
        for r in results:
            recall_results.append(RecallResult(
                chunk_id=str(r.get("chunk_id", "")),
                text=r.get("text", ""),
                score=r.get("score", 0.0),
                doc_id=str(r.get("doc_id", "")),
                page_range=r.get("page_range", []),
                heading_hierarchy=r.get("heading_hierarchy", []),
                source="summary",
            ))

        return recall_results


summary_recaller = SummaryRecaller()
