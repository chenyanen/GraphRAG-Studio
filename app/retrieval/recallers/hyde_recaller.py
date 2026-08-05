"""HyDE (Hypothetical Document Embedding) recall.

Generates a hypothetical answer to the query, then uses its embedding
for retrieval. The hypothesis document should contain relevant terms
that match actual documents.
"""
from app.models.response import RecallResult
from app.storage.qdrant_store import qdrant_store
from app.llm.embedder import embedder
from app.llm.client import llm_client

HYDE_PROMPT = """请根据以下问题，写一段可能包含答案的文本。不需要准确，只需要包含相关的关键词和概念。

问题：{query}

请直接输出一段文本，不要解释："""


class HyDERecaller:
    """Recall using Hypothetical Document Embedding."""

    async def recall(
        self,
        query: str,
        top_k: int = 10,
        doc_id: str | None = None,
        tenant_id: str | None = None,
        kb_ids: list[str] | None = None,
    ) -> list[RecallResult]:
        """Generate hypothetical document, then retrieve by its embedding."""
        # Generate hypothetical answer
        hypothesis = await self._generate_hypothesis(query)

        if not hypothesis:
            return []

        # Encode hypothesis
        hypothesis_vector = embedder.encode([hypothesis])[0]

        # Search Qdrant with hypothesis vector
        results = qdrant_store.search(
            query_vector=hypothesis_vector,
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
                source="hyde",
            ))

        return recall_results

    async def _generate_hypothesis(self, query: str) -> str:
        """Generate a hypothetical document that answers the query."""
        try:
            prompt = HYDE_PROMPT.format(query=query)
            messages = [{"role": "user", "content": prompt}]
            return await llm_client.generate(messages, max_tokens=300)
        except Exception:
            return ""


hyde_recaller = HyDERecaller()
