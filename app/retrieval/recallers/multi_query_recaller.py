"""Multi-Query Recall.

Generates multiple variant questions from the original query,
then retrieves using Dense + BM25 for each variant.
"""
import asyncio
import json
import logging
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


class BM25Scorer:
    """Simple BM25 scorer for keyword matching."""

    def __init__(self, k1: float = 1.5, b: float = 0.75):
        self.k1 = k1
        self.b = b

    def score(self, query: str, documents: list[dict], top_k: int = 10) -> list[RecallResult]:
        """Score documents against query using BM25."""
        if not documents:
            return []

        from collections import Counter
        import math

        query_terms = self._tokenize(query)
        if not query_terms:
            return []

        doc_count = len(documents)
        doc_lengths = []
        term_freqs = []

        for doc in documents:
            tokens = self._tokenize(doc.get("text", ""))
            doc_lengths.append(len(tokens))
            term_freqs.append(Counter(tokens))

        avg_doc_length = sum(doc_lengths) / doc_count if doc_count > 0 else 0

        idf = {}
        for term in query_terms:
            doc_freq = sum(1 for tf in term_freqs if term in tf)
            idf[term] = math.log((doc_count - doc_freq + 0.5) / (doc_freq + 0.5) + 1)

        scores = []
        for i, doc in enumerate(documents):
            score = 0.0
            tf = term_freqs[i]
            dl = doc_lengths[i]
            for term in query_terms:
                if term not in tf:
                    continue
                term_score = (
                    idf[term]
                    * (tf[term] * (self.k1 + 1))
                    / (tf[term] + self.k1 * (1 - self.b + self.b * dl / avg_doc_length))
                )
                score += term_score
            scores.append((score, i))

        scores.sort(reverse=True)

        results = []
        for score, idx in scores[:top_k]:
            if score <= 0:
                continue
            doc = documents[idx]
            results.append(RecallResult(
                chunk_id=str(doc.get("chunk_id", doc.get("id", ""))),
                text=doc.get("text", ""),
                score=min(score / 10.0, 1.0),
                doc_id=str(doc.get("doc_id", "")),
                page_range=doc.get("page_range", []),
                heading_hierarchy=doc.get("heading_hierarchy", []),
                source="bm25",
            ))
        return results

    def _tokenize(self, text: str) -> list[str]:
        """Simple tokenizer for Chinese and English text."""
        text = text.lower()
        tokens = []
        for char in text:
            if '一' <= char <= '鿿':
                tokens.append(char)
            elif char.isalnum():
                tokens.append(char)

        words = []
        current = ""
        for t in tokens:
            if t.isascii() and t.isalnum():
                current += t
            else:
                if current:
                    words.append(current)
                    current = ""
                words.append(t)
        if current:
            words.append(current)
        return [w for w in words if len(w) > 0]


class MultiQueryRecaller:
    """Recall using multiple query variants with Dense + BM25."""

    def __init__(self):
        self.bm25_scorer = BM25Scorer()
        self._cached_chunks = None

    async def recall(
        self,
        query: str,
        top_k: int = 10,
        doc_id: str | None = None,
    ) -> tuple[list[RecallResult], list[RecallResult]]:
        """Generate variants, then retrieve Dense + BM25 for each.

        Returns:
            (dense_results, bm25_results) - each contains results from all queries
        """
        # Generate variant questions
        variants = await self._generate_variants(query)
        all_queries = [query] + variants
        logger.info(f"Multi-Query: {len(all_queries)} queries (original + {len(variants)} variants)")

        # Fetch chunks for BM25 (cached)
        chunks = await self._fetch_chunks(doc_id)

        # Run Dense and BM25 for each query concurrently
        dense_tasks = [self._dense_recall(q, top_k, doc_id) for q in all_queries]
        bm25_tasks = [self._bm25_recall(q, chunks, top_k) for q in all_queries]

        dense_results_list, bm25_results_list = await asyncio.gather(
            asyncio.gather(*dense_tasks),
            asyncio.gather(*bm25_tasks),
        )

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
        self, query: str, top_k: int, doc_id: str | None
    ) -> list[RecallResult]:
        """Dense vector recall for a single query."""
        try:
            query_vector = embedder.encode([query])[0]
            results = qdrant_store.search(
                query_vector=query_vector,
                top_k=top_k,
                doc_id=doc_id,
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
        self, query: str, chunks: list[dict], top_k: int
    ) -> list[RecallResult]:
        """BM25 recall for a single query."""
        try:
            return self.bm25_scorer.score(query, chunks, top_k)
        except Exception as e:
            logger.warning(f"BM25 recall failed: {e}")
            return []

    async def _fetch_chunks(self, doc_id: str | None = None) -> list[dict]:
        """Fetch chunks from PostgreSQL (cached)."""
        if self._cached_chunks is not None and doc_id is None:
            return self._cached_chunks

        if not pg_store.pool:
            return []

        async with pg_store.pool.acquire() as conn:
            if doc_id:
                rows = await conn.fetch(
                    "SELECT id as chunk_id, doc_id, text, page_range, heading_hierarchy FROM chunks WHERE doc_id = $1",
                    doc_id,
                )
            else:
                rows = await conn.fetch(
                    "SELECT id as chunk_id, doc_id, text, page_range, heading_hierarchy FROM chunks LIMIT 10000",
                )
            chunks = [dict(r) for r in rows]
            if doc_id is None:
                self._cached_chunks = chunks
            return chunks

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
