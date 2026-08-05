"""Cross-encoder reranker using SiliconFlow API or Ollama local model."""
import logging
import math
import httpx
from app.config import settings
from app.models.response import RecallResult

logger = logging.getLogger(__name__)

MAX_DOC_LENGTH = 1024


class CrossEncoderReranker:
    """Rerank using BAAI/bge-reranker-v2-m3 via SiliconFlow API."""

    def __init__(self):
        self._client = httpx.AsyncClient(
            timeout=30.0,
            headers={"Authorization": f"Bearer {settings.reranker_api_key}"},
        )

    async def rerank(
        self,
        query: str,
        results: list[RecallResult],
        top_k: int = 8,
    ) -> list[RecallResult]:
        """Rerank results via cross-encoder model API."""
        if not results:
            return []

        documents = [r.text[:MAX_DOC_LENGTH] for r in results]

        try:
            response = await self._client.post(
                f"{settings.reranker_base_url}/rerank",
                json={
                    "model": settings.reranker_model,
                    "query": query,
                    "documents": documents,
                    "top_n": top_k,
                    "return_documents": False,
                },
            )
            response.raise_for_status()
            data = response.json()
        except Exception as e:
            logger.warning(f"Cross-encoder rerank failed: {e}")
            return results[:top_k]

        ranked = data.get("results", [])
        reranked = []
        for item in ranked[:top_k]:
            idx = item["index"]
            score = item["relevance_score"]
            r = results[idx]
            reranked.append(RecallResult(
                chunk_id=r.chunk_id,
                text=r.text,
                score=score,
                doc_id=r.doc_id,
                page_range=r.page_range,
                heading_hierarchy=r.heading_hierarchy,
                source=f"reranked({r.source})",
            ))

        return reranked


class LocalReranker:
    """Rerank using a local cross-encoder reranker service (e.g. sentence-transformers)."""

    def __init__(self, base_url: str = "http://localhost:8001"):
        self.base_url = base_url.rstrip("/")
        self._client = httpx.AsyncClient(timeout=30.0)

    async def rerank(
        self,
        query: str,
        results: list[RecallResult],
        top_k: int = 8,
    ) -> list[RecallResult]:
        """Rerank results via local cross-encoder service."""
        if not results:
            return []

        documents = [r.text[:MAX_DOC_LENGTH] for r in results]

        try:
            response = await self._client.post(
                f"{self.base_url}/rerank",
                json={
                    "query": query,
                    "documents": documents,
                    "top_k": top_k,
                },
            )
            response.raise_for_status()
            data = response.json()
        except Exception as e:
            logger.warning(f"Local reranker failed: {type(e).__name__}: {e}")
            return results[:top_k]

        ranked = data.get("results", [])
        reranked = []
        for item in ranked[:top_k]:
            idx = item["index"]
            score = item["score"]
            r = results[idx]
            reranked.append(RecallResult(
                chunk_id=r.chunk_id,
                text=r.text,
                score=score,
                doc_id=r.doc_id,
                page_range=r.page_range,
                heading_hierarchy=r.heading_hierarchy,
                source=f"reranked({r.source})",
            ))

        return reranked


class OllamaReranker:
    """Rerank using Ollama local embedding model (bi-encoder approach).

    Uses cosine similarity between query and document embeddings.
    Not as accurate as cross-encoder, but works without external API.
    """

    def __init__(self, model: str = "xitao/bge-reranker-v2-m3",
                 base_url: str = "http://localhost:11434"):
        self.model = model
        self.base_url = base_url.rstrip("/")
        self._client = httpx.AsyncClient(timeout=60.0)

    async def _embed(self, texts: list[str]) -> list[list[float]]:
        """Get embeddings from Ollama."""
        resp = await self._client.post(
            f"{self.base_url}/api/embed",
            json={"model": self.model, "input": texts},
        )
        resp.raise_for_status()
        return resp.json()["embeddings"]

    @staticmethod
    def _cosine_similarity(a: list[float], b: list[float]) -> float:
        """Compute cosine similarity between two vectors."""
        dot = sum(x * y for x, y in zip(a, b))
        norm_a = math.sqrt(sum(x * x for x in a))
        norm_b = math.sqrt(sum(x * x for x in b))
        if norm_a == 0 or norm_b == 0:
            return 0.0
        return dot / (norm_a * norm_b)

    async def rerank(
        self,
        query: str,
        results: list[RecallResult],
        top_k: int = 8,
    ) -> list[RecallResult]:
        """Rerank results by embedding cosine similarity."""
        if not results:
            return []

        try:
            documents = [r.text[:MAX_DOC_LENGTH] for r in results]
            all_texts = [query] + documents
            embeddings = await self._embed(all_texts)

            query_emb = embeddings[0]
            doc_embs = embeddings[1:]

            scored = []
            for i, (r, doc_emb) in enumerate(zip(results, doc_embs)):
                sim = self._cosine_similarity(query_emb, doc_emb)
                scored.append((sim, i, r))

            scored.sort(key=lambda x: x[0], reverse=True)

            reranked = []
            for score, idx, r in scored[:top_k]:
                # Normalize to 0-1 range (cosine is -1 to 1)
                normalized_score = (score + 1) / 2
                reranked.append(RecallResult(
                    chunk_id=r.chunk_id,
                    text=r.text,
                    score=round(normalized_score, 4),
                    doc_id=r.doc_id,
                    page_range=r.page_range,
                    heading_hierarchy=r.heading_hierarchy,
                    source=f"reranked({r.source})",
                ))

            return reranked

        except Exception as e:
            logger.warning(f"Ollama rerank failed: {e}")
            return results[:top_k]


def create_reranker():
    """Factory: use local service first, then SiliconFlow, else Ollama."""
    if settings.reranker_local_url:
        logger.info(f"Using local cross-encoder reranker at {settings.reranker_local_url}")
        return LocalReranker(base_url=settings.reranker_local_url)
    if settings.reranker_api_key:
        logger.info("Using SiliconFlow cross-encoder reranker")
        return CrossEncoderReranker()
    else:
        logger.info("Using Ollama local embedding reranker (xitao/bge-reranker-v2-m3)")
        return OllamaReranker(
            model="xitao/bge-reranker-v2-m3",
            base_url=settings.ollama_base_url,
        )


cross_encoder_reranker = create_reranker()
