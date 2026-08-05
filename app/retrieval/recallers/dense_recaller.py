from app.storage.qdrant_store import qdrant_store
from app.llm.embedder import embedder
from app.models.response import RecallResult


class DenseRecaller:
    def recall(self, query: str, top_k: int = 20, doc_id: str | None = None, tenant_id: str | None = None, kb_ids: list[str] | None = None) -> list[RecallResult]:
        # Encode query
        query_vector = embedder.encode([query])[0]

        # Search Qdrant
        results = qdrant_store.search(
            query_vector=query_vector,
            top_k=top_k,
            doc_id=doc_id,
            tenant_id=tenant_id,
            kb_ids=kb_ids,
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
                source="dense",
            ))

        return recall_results


dense_recaller = DenseRecaller()
