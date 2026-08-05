"""Cross-Encoder style reranking using LLM.

Uses LLM to score relevance of query-document pairs for more
accurate ranking than embedding similarity alone.
"""
import json
import logging
import time
import asyncio
from app.models.response import RecallResult
from app.llm.client import llm_client

logger = logging.getLogger(__name__)

RERANK_PROMPT = """你是一个文档相关性评估专家。请评估以下文档片段与用户查询的相关性。

## 用户查询
{query}

## 文档片段
{text}

## 输出要求
请严格按以下 JSON 格式输出，不要输出其他内容：
{{
  "score": 0.8,
  "reason": "简短说明相关性判断理由"
}}

score 范围 0-1，1 表示完全相关，0 表示完全不相关。"""


class LLMReranker:
    """Rerank recall results using LLM relevance scoring."""

    async def rerank(
        self,
        query: str,
        results: list[RecallResult],
        top_k: int = 8,
    ) -> list[RecallResult]:
        """Rerank results by LLM relevance scoring."""
        if not results:
            return []

        # Score each result concurrently (limit to top_k to reduce LLM calls)
        results_to_rerank = results[:top_k]
        tasks = [self._score_relevance(query, r.text) for r in results_to_rerank]
        scores = await asyncio.gather(*tasks)
        scored_results = list(zip(scores, results_to_rerank))

        # Sort by score descending
        scored_results.sort(key=lambda x: x[0], reverse=True)

        # Update scores and return top_k
        reranked = []
        for score, result in scored_results[:top_k]:
            reranked.append(RecallResult(
                chunk_id=result.chunk_id,
                text=result.text,
                score=score,
                doc_id=result.doc_id,
                page_range=result.page_range,
                heading_hierarchy=result.heading_hierarchy,
                source=f"reranked({result.source})",
            ))

        return reranked

    async def _score_relevance(self, query: str, text: str) -> float:
        """Score relevance of a document to the query."""
        try:
            # Truncate text to avoid exceeding context
            truncated_text = text[:500]
            prompt = RERANK_PROMPT.format(query=query, text=truncated_text)
            messages = [{"role": "user", "content": prompt}]
            response = await llm_client.generate(messages, max_tokens=100)

            # Parse JSON response with robust extraction
            response = response.strip()
            if response.startswith("```"):
                response = response.split("\n", 1)[1] if "\n" in response else response[3:]
                response = response.rsplit("```", 1)[0]

            # Try direct JSON parse first
            try:
                data = json.loads(response)
                return float(data.get("score", 0.5))
            except json.JSONDecodeError:
                # Fallback: extract score with regex
                import re
                match = re.search(r'"score"\s*:\s*([0-9.]+)', response)
                if match:
                    return float(match.group(1))
                return 0.5
        except Exception as e:
            logger.warning(f"Reranking score failed: {e}")
            return 0.5


class CascadeReranker:
    """Multi-stage cascading reranker."""

    def __init__(self):
        from app.reranking.cross_encoder import cross_encoder_reranker
        self.reranker = cross_encoder_reranker

    async def rerank(
        self,
        query: str,
        results: list[RecallResult],
        top_k: int = 8,
    ) -> list[RecallResult]:
        """Perform cascading rerank: pre-filter then cross-encoder rerank."""
        if not results:
            return []

        # Stage 1: Pre-filter by score threshold
        t0 = time.time()
        pre_filtered = [r for r in results if r.score > 0.3]
        if len(pre_filtered) < top_k:
            pre_filtered = results[:top_k * 2]
        self._last_prefilter_time = round(time.time() - t0, 3)

        # Stage 2: Cross-encoder rerank
        t0 = time.time()
        result = await self.reranker.rerank(query, pre_filtered, top_k)
        self._last_cross_encoder_time = round(time.time() - t0, 3)
        return result


cascade_reranker = CascadeReranker()
