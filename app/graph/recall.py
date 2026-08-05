"""Graph-based recallers for entity knowledge graph retrieval.

GraphLocalRecaller: Query entity extraction → graph traversal → related chunks
GraphGlobalRecaller: Query embedding → community summary search → entity chunks
"""
import asyncio
import json
import logging
import time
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
        self, query: str, top_k: int = 20, doc_id: str | None = None,
        kb_ids: list[str] | None = None,
    ) -> list[RecallResult]:
        """Extract entities from query, find in graph, return related chunks."""
        try:
            # Step 1: Extract entities from query
            t0 = time.time()
            query_entities = await self._extract_query_entities(query)
            self._last_entity_extraction_time = round(time.time() - t0, 3)
            if not query_entities:
                return []

            # Step 2: For each query entity, find matching entities in Kuzu
            t0 = time.time()
            all_entity_names = []
            search_kb_ids = kb_ids if kb_ids else [""]
            for kb_id in search_kb_ids:
                for qe in query_entities:
                    matches = await kuzu_store.search_entities(qe, kb_id=kb_id, limit=5)
                    for m in matches:
                        name = m.get("name", "")
                        if name and name not in all_entity_names:
                            all_entity_names.append(name)

            if not all_entity_names:
                self._last_graph_traversal_time = round(time.time() - t0, 3)
                return []

            # Step 3: Get chunks mentioning these entities
            chunk_rows = []
            for kb_id in search_kb_ids:
                rows = await kuzu_store.get_chunks_for_entities(all_entity_names, kb_id=kb_id, limit=top_k * 2)
                chunk_rows.extend(rows)
            self._last_graph_traversal_time = round(time.time() - t0, 3)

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
        self, query: str, top_k: int = 20, doc_id: str | None = None,
        kb_ids: list[str] | None = None,
    ) -> list[RecallResult]:
        """Search community summaries for global context, then get entity chunks."""
        try:
            # Step 1: Embed query and search community summaries
            t0 = time.time()
            query_vector = embedder.encode([query])[0]
            community_results = qdrant_store.search(
                query_vector=query_vector,
                top_k=5,
                collection_name="rag_communities",
            )
            self._last_community_search_time = round(time.time() - t0, 3)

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
            t0 = time.time()
            chunk_rows = []
            search_kb_ids = kb_ids if kb_ids else [""]
            for kb_id in search_kb_ids:
                rows = await kuzu_store.get_chunks_for_entities(all_entity_names[:20], kb_id=kb_id, limit=top_k * 2)
                chunk_rows.extend(rows)
            self._last_chunk_fetch_time = round(time.time() - t0, 3)

            # Step 4: Build RecallResults
            results = []
            seen = set()
            for row in chunk_rows:
                cid = row.get("chunk_id", "")
                if cid in seen:
                    continue
                seen.add(cid)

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
