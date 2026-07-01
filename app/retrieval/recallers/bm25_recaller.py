"""BM25 sparse recall using TF-IDF scoring.

Implements BM25 algorithm for keyword-based retrieval.
Uses PostgreSQL full-text search when available, falls back to in-memory scoring.
"""
import math
import re
from collections import Counter
from app.models.response import RecallResult
from app.storage.postgres_store import pg_store


class BM25Scorer:
    """In-memory BM25 scorer."""

    def __init__(self, k1: float = 1.5, b: float = 0.75):
        self.k1 = k1
        self.b = b

    def score(
        self,
        query: str,
        documents: list[dict],
        top_k: int = 20,
    ) -> list[RecallResult]:
        """Score documents against query using BM25."""
        if not documents:
            return []

        query_terms = self._tokenize(query)
        if not query_terms:
            return []

        # Calculate document statistics
        doc_count = len(documents)
        doc_lengths = []
        term_freqs = []

        for doc in documents:
            tokens = self._tokenize(doc.get("text", ""))
            doc_lengths.append(len(tokens))
            term_freqs.append(Counter(tokens))

        avg_doc_length = sum(doc_lengths) / doc_count if doc_count > 0 else 0

        # Calculate IDF for each query term
        idf = {}
        for term in query_terms:
            doc_freq = sum(1 for tf in term_freqs if term in tf)
            idf[term] = math.log((doc_count - doc_freq + 0.5) / (doc_freq + 0.5) + 1)

        # Score each document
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

        # Sort by score descending
        scores.sort(reverse=True)

        # Build results
        results = []
        for score, idx in scores[:top_k]:
            if score <= 0:
                continue
            doc = documents[idx]
            results.append(RecallResult(
                chunk_id=str(doc.get("chunk_id", doc.get("id", ""))),
                text=doc.get("text", ""),
                score=min(score / 10.0, 1.0),  # Normalize to 0-1
                doc_id=str(doc.get("doc_id", "")),
                page_range=doc.get("page_range", []),
                heading_hierarchy=doc.get("heading_hierarchy", []),
                source="bm25",
            ))

        return results

    def _tokenize(self, text: str) -> list[str]:
        """Simple tokenizer for Chinese and English text."""
        # Lowercase and split by non-alphanumeric characters
        text = text.lower()
        # Split Chinese characters individually, keep English words
        tokens = []
        # Simple approach: split by whitespace and punctuation, keep Chinese chars
        for char in text:
            if '一' <= char <= '鿿':
                tokens.append(char)
            elif char.isalnum():
                tokens.append(char)

        # Join consecutive alphanum chars into words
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


class BM25Recaller:
    """BM25 recall using PostgreSQL full-text search or in-memory scoring."""

    def __init__(self):
        self.scorer = BM25Scorer()

    async def recall(
        self,
        query: str,
        top_k: int = 20,
        doc_id: str | None = None,
    ) -> list[RecallResult]:
        """Recall chunks using BM25 scoring."""
        # Fetch all chunks (in production, use PostgreSQL full-text search)
        chunks = await self._fetch_chunks(doc_id)
        return self.scorer.score(query, chunks, top_k)

    async def _fetch_chunks(self, doc_id: str | None = None) -> list[dict]:
        """Fetch chunks from PostgreSQL."""
        if not pg_store.pool:
            return []

        async with pg_store.pool.acquire() as conn:
            if doc_id:
                rows = await conn.fetch(
                    "SELECT id as chunk_id, doc_id, text, page_range, heading_hierarchy, metadata FROM chunks WHERE doc_id = $1",
                    doc_id,
                )
            else:
                rows = await conn.fetch(
                    "SELECT id as chunk_id, doc_id, text, page_range, heading_hierarchy, metadata FROM chunks LIMIT 10000",
                )
            return [dict(r) for r in rows]


bm25_recaller = BM25Recaller()
