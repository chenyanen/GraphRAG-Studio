"""Graph-based recallers for entity knowledge graph retrieval.

GraphLocalRecaller: Query entity extraction → graph traversal → related chunks
GraphGlobalRecaller: Query embedding → community summary search → entity chunks
"""
import asyncio
import json
import logging
from app.models.response import RecallResult
from app.llm.client import llm_client
from app.llm.embedder import embedder
from app.storage.qdrant_store import qdrant_store
from app.graph.kuzu_store import kuzu_store
from app.config import settings

logger = logging.getLogger(__name__)

QUERY_ENTITY_PROMPT = """你是一个查询分析专家。请从用户问题中提取关键实体，用于知识图谱检索。

## 用户问题
{query}

## 任务
提取问题中提到的实体（人名、组织、地点、概念、事件、产品等）。

## 输出格式
严格按以下 JSON 格式输出，不要输出其他任何内容：
{{
  "entities": ["实体1", "实体2", "实体3"]
}}

只提取 1-5 个最关键的实体。如果问题中没有明确实体，返回空数组。"""


class GraphLocalRecaller:
    """Recall chunks via entity linking and graph traversal."""

    async def recall(
        self, query: str, top_k: int = 20, doc_id: str | None = None
    ) -> list[RecallResult]:
        """Extract entities from query, find in graph, return related chunks."""
        try:
            # Step 1: Extract entities from query
            query_entities = await self._extract_query_entities(query)
            if not query_entities:
                return []

            # Step 2: For each query entity, find matching entities in Kuzu
            all_entity_names = []
            for qe in query_entities:
                matches = await kuzu_store.search_entities(qe, limit=5)
                for m in matches:
                    name = m.get("name", "")
                    if name and name not in all_entity_names:
                        all_entity_names.append(name)

            if not all_entity_names:
                return []

            # Step 3: Get chunks mentioning these entities
            chunk_rows = await kuzu_store.get_chunks_for_entities(all_entity_names, limit=top_k * 2)

            # Step 4: Build RecallResults
            results = []
            seen = set()
            for row in chunk_rows:
                cid = row.get("chunk_id", "")
                if cid in seen:
                    continue
                seen.add(cid)

                results.append(RecallResult(
                    chunk_id=cid,
                    text=row.get("text_preview", ""),
                    score=min(row.get("weight", 1.0) / 10.0, 0.9),
                    doc_id=str(row.get("doc_id", "")),
                    page_range=[],
                    heading_hierarchy=[],
                    source="graph_local",
                ))

            results.sort(key=lambda x: x.score, reverse=True)
            return results[:top_k]

        except Exception as e:
            logger.warning(f"GraphLocalRecaller failed: {e}")
            return []

    async def _extract_query_entities(self, query: str) -> list[str]:
        """Use LLM to extract entities from the query."""
        try:
            prompt = QUERY_ENTITY_PROMPT.format(query=query)
            messages = [{"role": "user", "content": prompt}]
            response = await llm_client.generate(messages, max_tokens=150)

            response = response.strip()
            if response.startswith("```"):
                response = response.split("\n", 1)[1] if "\n" in response else response[3:]
                response = response.rsplit("```", 1)[0]

            data = json.loads(response)
            return [e.strip() for e in data.get("entities", []) if e.strip()][:5]
        except Exception as e:
            logger.warning(f"Query entity extraction failed: {e}")
            return []


class GraphGlobalRecaller:
    """Recall chunks via community summary vector search."""

    async def recall(
        self, query: str, top_k: int = 20, doc_id: str | None = None
    ) -> list[RecallResult]:
        """Search community summaries for global context, then get entity chunks."""
        try:
            # Step 1: Embed query and search community summaries
            query_vector = embedder.encode([query])[0]
            community_results = qdrant_store.search(
                query_vector=query_vector,
                top_k=5,
                collection_name="rag_communities",
            )

            if not community_results:
                return []

            # Step 2: Collect entity names from top communities
            all_entity_names = []
            for cr in community_results:
                entity_names = cr.get("entity_names", [])
                for name in entity_names:
                    if name not in all_entity_names:
                        all_entity_names.append(name)

            if not all_entity_names:
                return []

            # Step 3: Get chunks for these entities
            chunk_rows = await kuzu_store.get_chunks_for_entities(all_entity_names[:20], limit=top_k * 2)

            # Step 4: Build RecallResults
            results = []
            seen = set()
            for row in chunk_rows:
                cid = row.get("chunk_id", "")
                if cid in seen:
                    continue
                seen.add(cid)

                # Score: community relevance * chunk weight
                score = min(row.get("weight", 1.0) / 10.0, 0.8)

                results.append(RecallResult(
                    chunk_id=cid,
                    text=row.get("text_preview", ""),
                    score=score,
                    doc_id=str(row.get("doc_id", "")),
                    page_range=[],
                    heading_hierarchy=[],
                    source="graph_global",
                ))

            results.sort(key=lambda x: x.score, reverse=True)
            return results[:top_k]

        except Exception as e:
            logger.warning(f"GraphGlobalRecaller failed: {e}")
            return []


graph_local_recaller = GraphLocalRecaller()
graph_global_recaller = GraphGlobalRecaller()
