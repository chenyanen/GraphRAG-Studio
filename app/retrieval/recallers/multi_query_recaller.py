"""Multi-Query Recall.

Generates multiple variant questions from the original query,
then retrieves using Dense + BM25 for each variant.
"""
import asyncio
import json
import logging
import time
from uuid import UUID
from app.models.response import RecallResult
from app.storage.qdrant_store import qdrant_store
from app.llm.embedder import embedder
from app.llm.client import llm_client
from app.storage.postgres_store import pg_store

logger = logging.getLogger(__name__)

MULTI_QUERY_PROMPT = """请根据以下问题，生成3个不同角度或措辞的相似问题。这些问题应该指向同一个答案，但用不同的方式表达。

原始问题：{query}

请严格按以下 JSON 格式输出，不要输出其他内容：
{{
  "questions": [
    "变体问题1",
    "变体问题2",
    "变体问题3"
  ]
}}"""


class MultiQueryRecaller:
    """Recall using multiple query variants with Dense + BM25."""

    def __init__(self):
        pass

    async def recall(
        self,
        query: str,
        top_k: int = 10,
        doc_id: str | None = None,
        tenant_id: str | None = None,
        kb_ids: list[str] | None = None,
    ) -> tuple[list[RecallResult], list[RecallResult]]:
        """Generate variants, then retrieve Dense + BM25 for each.

        Returns:
            (dense_results, bm25_results) - each contains results from all queries
        """
        # Generate variant questions
        t0 = time.time()
        variants = await self._generate_variants(query)
        all_queries = [query] + variants
        self._last_query_expansion_time = round(time.time() - t0, 3)
        logger.info(f"Multi-Query: {len(all_queries)} queries (original + {len(variants)} variants), expansion took {self._last_query_expansion_time}s")

        # Run Dense and BM25 for each query concurrently
        t0 = time.time()
        dense_tasks = [self._dense_recall(q, top_k, doc_id, tenant_id, kb_ids) for q in all_queries]
        bm25_tasks = [self._bm25_recall(q, top_k, doc_id, tenant_id, kb_ids) for q in all_queries]

        dense_results_list, bm25_results_list = await asyncio.gather(
            asyncio.gather(*dense_tasks),
            asyncio.gather(*bm25_tasks),
        )
        self._last_search_time = round(time.time() - t0, 3)

        # Merge Dense results
        dense_merged = self._merge_results(dense_results_list, top_k)
        # Merge BM25 results
        bm25_merged = self._merge_results(bm25_results_list, top_k)

        return dense_merged, bm25_merged

    async def _generate_variants(self, query: str) -> list[str]:
        """Generate 3 variant questions."""
        try:
            prompt = MULTI_QUERY_PROMPT.format(query=query)
            messages = [{"role": "user", "content": prompt}]
            response = await llm_client.generate(messages, max_tokens=200)

            response = response.strip()
            if response.startswith("```"):
                response = response.split("\n", 1)[1] if "\n" in response else response[3:]
                response = response.rsplit("```", 1)[0]

            data = json.loads(response)
            questions = data.get("questions", [])
            return [q for q in questions if q.strip()][:3]
        except Exception as e:
            logger.warning(f"Multi-Query generation failed: {e}")
            return []

    async def _dense_recall(
        self, query: str, top_k: int, doc_id: str | None, tenant_id: str | None = None, kb_ids: list[str] | None = None,
    ) -> list[RecallResult]:
        """Dense vector recall for a single query."""
        try:
            query_vector = embedder.encode([query])[0]
            results = qdrant_store.search(
                query_vector=query_vector,
                top_k=top_k,
                doc_id=doc_id,
                tenant_id=tenant_id,
                kb_ids=kb_ids,
            )
            return [
                RecallResult(
                    chunk_id=str(r.get("chunk_id", "")),
                    text=r.get("text", ""),
                    score=r.get("score", 0.0),
                    doc_id=str(r.get("doc_id", "")),
                    page_range=r.get("page_range", []),
                    heading_hierarchy=r.get("heading_hierarchy", []),
                    source="dense",
                )
                for r in results
            ]
        except Exception as e:
            logger.warning(f"Dense recall failed: {e}")
            return []

    async def _bm25_recall(
        self, query: str, top_k: int, doc_id: str | None, tenant_id: str | None = None, kb_ids: list[str] | None = None,
    ) -> list[RecallResult]:
        """BM25/FTS recall for a single query via PostgreSQL."""
        try:
            doc_uuid = UUID(doc_id) if doc_id else None
            tenant_uuid = UUID(tenant_id) if tenant_id else None
            kb_uuids = [UUID(k) for k in kb_ids] if kb_ids else None
            rows = await pg_store.fts_search(query, top_k=top_k, doc_id=doc_uuid, tenant_id=tenant_uuid, kb_ids=kb_uuids)

            if not rows:
                return []

            max_score = rows[0]["score"] if rows[0]["score"] > 0 else 1.0

            return [
                RecallResult(
                    chunk_id=str(r["chunk_id"]),
                    text=r["text"],
                    score=r["score"] / max_score,
                    doc_id=str(r["doc_id"]),
                    page_range=r.get("page_range") or [],
                    heading_hierarchy=r.get("heading_hierarchy") or [],
                    source="bm25",
                )
                for r in rows
            ]
        except Exception as e:
            logger.warning(f"FTS recall failed: {e}")
            return []

    def _merge_results(
        self, results_list: list[list[RecallResult]], top_k: int
    ) -> list[RecallResult]:
        """Merge and deduplicate results from multiple queries."""
        seen = set()
        merged = []
        for results in results_list:
            for r in results:
                if r.chunk_id not in seen:
                    seen.add(r.chunk_id)
                    merged.append(r)
        merged.sort(key=lambda x: x.score, reverse=True)
        return merged[:top_k]


multi_query_recaller = MultiQueryRecaller()
