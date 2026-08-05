"""Graph construction pipeline.

Orchestrates entity extraction, deduplication, Kuzu writes,
cross-chunk relation inference, community detection, and summarization.
"""
import asyncio
import json
import logging
import time
from app.models.graph import ExtractedEntities
from app.graph.kuzu_store import kuzu_store, _entity_key, _esc
from app.graph.extractor import entity_extractor
from app.graph.fusion import fusion
from app.llm.client import llm_client
from app.llm.embedder import embedder
from app.config import settings

logger = logging.getLogger(__name__)

CROSS_CHUNK_RELATION_PROMPT = """你是一个知识图谱构建专家。以下是从同一篇文档中提取的实体列表及其描述，请推断这些实体之间是否存在缺失的关系。

## 实体列表
{entity_list}

## 已有关系（无需重复）
{existing_relations}

## 任务
基于实体的名称和描述，推断实体之间可能存在但被遗漏的关系。只添加有明确逻辑关联的关系。

## 输出格式
严格按以下 JSON 格式输出，不要输出其他内容：
{{
  "relations": [
    {{"source": "实体A", "target": "实体B", "relation": "关系类型", "description": "关系说明"}}
  ]
}}

如果没有任何新关系，返回 {{"relations": []}}。"""


class GraphBuilder:
    """Build the entity knowledge graph for a document."""

    async def build_for_document(
        self,
        doc_id: str,
        chunk_dicts: list[dict],
        chunk_ids: list[str],
        doc_title: str = "",
        kb_id: str = "",
    ) -> dict:
        """Build the full knowledge graph for a document.

        Args:
            doc_id: Document UUID.
            chunk_dicts: List of chunk dicts with 'text' key.
            chunk_ids: List of chunk UUIDs.
            doc_title: Human-readable document title for the DocumentNode.
            kb_id: Knowledge base ID for graph isolation.
        """
        doc_id = str(doc_id)
        chunk_ids = [str(cid) for cid in chunk_ids]
        texts = [cd["text"] for cd in chunk_dicts]
        timings = {}

        logger.info(f"GraphBuilder: extracting entities from {len(texts)} chunks for doc {doc_id} (kb: {kb_id})")

        # Step 1: Extract entities from each chunk
        t0 = time.time()
        all_extracted = await entity_extractor.extract_batch(texts)
        timings["entity_extraction"] = round(time.time() - t0, 3)

        # Step 2: Aggregate and deduplicate
        merged = self._merge_extractions(all_extracted)
        logger.info(
            f"GraphBuilder: extracted {len(merged.entities)} unique entities, "
            f"{len(merged.relations)} relations from doc {doc_id}"
        )

        # Step 2a: Match against existing entities via embeddings (scoped to KB)
        entity_dicts = [{"name": e.name, "type": e.type, "description": e.description}
                        for e in merged.entities]
        t0 = time.time()
        fusion_map = await fusion.match_new_entities(entity_dicts, kb_id=kb_id)
        timings["entity_fusion"] = round(time.time() - t0, 3)
        if fusion_map:
            merged = self._apply_fusion(merged, fusion_map)
            logger.info(f"GraphBuilder: fused {len(fusion_map)} entities with existing ones")

        # Step 2b: Infer cross-chunk relations (document-level consolidation)
        t0 = time.time()
        cross_chunk_relations = await self._infer_cross_chunk_relations(merged)
        timings["cross_chunk_relations"] = round(time.time() - t0, 3)
        if cross_chunk_relations:
            logger.info(f"GraphBuilder: inferred {len(cross_chunk_relations)} cross-chunk relations")
            merged.relations.extend(cross_chunk_relations)

        # Step 3: Write to Kuzu
        # 3a: Upsert entities
        entity_dicts = [{"name": e.name, "type": e.type, "description": e.description}
                        for e in merged.entities]
        t0 = time.time()
        await kuzu_store.upsert_entities_batch(entity_dicts, kb_id=kb_id)

        # 3b: Create DocumentNode and link entities to document (batch)
        await kuzu_store.upsert_document_node(doc_id, doc_title or str(doc_id), kb_id=kb_id)
        doc_link_queries = []
        for entity in merged.entities:
            freq = entity.frequency if hasattr(entity, 'frequency') else 1
            ek = _entity_key(entity.name, kb_id)
            doc_link_queries.append(
                f"MATCH (e:Entity {{name_kb_id: '{_esc(ek)}'}}), (d:DocumentNode {{id: '{_esc(doc_id)}'}}) "
                f"MERGE (e)-[b:BELONGS_TO_DOC]->(d) "
                f"ON CREATE SET b.frequency = {freq} "
                f"ON MATCH SET b.frequency = b.frequency + {freq}"
            )
        await kuzu_store._execute_batch(doc_link_queries)

        # 3c: Upsert relations (batch)
        relation_dicts = [{"source": r.source, "target": r.target, "relation": r.relation,
                           "description": r.description} for r in merged.relations]
        await kuzu_store.upsert_relations_batch(relation_dicts, kb_id=kb_id)

        # 3d: Create ChunkNodes and MENTIONS links (batch)
        chunk_queries = []
        mention_queries = []
        for chunk_id, chunk_dict, extracted in zip(chunk_ids, chunk_dicts, all_extracted):
            tp = chunk_dict.get("text", "")[:200]
            chunk_queries.append(
                f"MERGE (c:ChunkNode {{id: '{_esc(chunk_id)}'}}) "
                f"ON CREATE SET c.doc_id = '{_esc(doc_id)}', c.kb_id = '{_esc(kb_id)}', c.text_preview = '{_esc(tp)}' "
                f"ON MATCH SET c.text_preview = '{_esc(tp)}'"
            )
            for entity in extracted.entities:
                if entity.name.strip():
                    ek = _entity_key(entity.name, kb_id)
                    mention_queries.append(
                        f"MATCH (c:ChunkNode {{id: '{_esc(chunk_id)}'}}), (e:Entity {{name_kb_id: '{_esc(ek)}'}}) "
                        f"MERGE (c)-[m:MENTIONS]->(e) "
                        f"ON CREATE SET m.count = 1, m.weight = 1.0 "
                        f"ON MATCH SET m.count = m.count + 1, m.weight = m.weight + 1.0"
                    )
        await kuzu_store._execute_batch(chunk_queries)
        await kuzu_store._execute_batch(mention_queries)
        timings["kuzu_writes"] = round(time.time() - t0, 3)

        # 3e: Upsert entity embeddings to Qdrant for future matching
        t0 = time.time()
        try:
            from app.storage.qdrant_store import qdrant_store
            e_texts = [f"{e_dict['name']} | {e_dict['type']} | {e_dict['description']}"
                      for e_dict in entity_dicts]
            e_embeddings = embedder.encode(e_texts)
            qdrant_store.upsert_entities(entity_dicts, e_embeddings)
        except Exception as e:
            logger.warning(f"Failed to upsert entity embeddings: {e}")
        timings["entity_embeddings"] = round(time.time() - t0, 3)

        logger.info(f"GraphBuilder: wrote graph for doc {doc_id} to Kuzu")

        # Step 4: Community detection and summarization (scoped to KB)
        comm_count = 0
        t0 = time.time()
        try:
            from app.graph.community import community_detector
            communities = community_detector.detect(await kuzu_store.export_graph(kb_id=kb_id))
            if communities:
                await kuzu_store.write_communities(communities, kb_id=kb_id)

                from app.graph.summarizer import community_summarizer
                await community_summarizer.summarize_communities(communities, kuzu_store)
                comm_count = len(communities)
                logger.info(f"GraphBuilder: detected and summarized {comm_count} communities")
        except Exception as e:
            logger.warning(f"GraphBuilder: community detection/summarization failed: {e}")
        timings["community_detection_summarization"] = round(time.time() - t0, 3)

        timings["total"] = round(sum(timings.values()), 3)
        timings["entity_count"] = len(merged.entities)
        timings["relation_count"] = len(merged.relations)
        timings["community_count"] = comm_count
        logger.info(f"GraphBuilder timings for doc {doc_id}: {timings}")

        return {
            "doc_id": doc_id,
            "entity_count": len(merged.entities),
            "relation_count": len(merged.relations),
            "community_count": comm_count,
            "timings": timings,
        }

    def _merge_extractions(self, extracted_list: list[ExtractedEntities]) -> ExtractedEntities:
        """Deduplicate entities and merge relations across chunks."""
        entity_map: dict[str, dict] = {}
        relation_set = set()
        merged_relations = []

        for extracted in extracted_list:
            for entity in extracted.entities:
                name = entity.name.strip()
                if not name:
                    continue
                key = name.lower()
                if key in entity_map:
                    entity_map[key]["frequency"] = entity_map[key].get("frequency", 1) + 1
                else:
                    entity_map[key] = {
                        "name": name,
                        "type": entity.type,
                        "description": entity.description,
                        "frequency": 1,
                    }

            for relation in extracted.relations:
                key = (
                    relation.source.lower(),
                    relation.target.lower(),
                    relation.relation.lower(),
                )
                if key not in relation_set:
                    relation_set.add(key)
                    merged_relations.append(relation)

        from app.models.graph import GraphEntity, GraphRelation
        return ExtractedEntities(
            entities=[GraphEntity(**v) for v in entity_map.values()],
            relations=merged_relations,
        )

    def _apply_fusion(self, merged: ExtractedEntities, fusion_map: dict[str, str]) -> ExtractedEntities:
        """Rename entities that should be merged into existing canonical names."""
        from app.models.graph import GraphEntity, GraphRelation

        entity_map = {}
        for e in merged.entities:
            canonical = fusion_map.get(e.name, e.name)
            if canonical in entity_map:
                entity_map[canonical]["frequency"] += getattr(e, 'frequency', 1)
            else:
                entity_map[canonical] = {
                    "name": canonical,
                    "type": e.type,
                    "description": e.description,
                    "frequency": getattr(e, 'frequency', 1),
                }

        new_relations = []
        for r in merged.relations:
            new_source = fusion_map.get(r.source, r.source)
            new_target = fusion_map.get(r.target, r.target)
            r.source = new_source
            r.target = new_target
            if r.source != r.target:
                new_relations.append(r)

        return ExtractedEntities(
            entities=[GraphEntity(**v) for v in entity_map.values()],
            relations=new_relations,
        )

    async def _infer_cross_chunk_relations(self, merged: ExtractedEntities) -> list:
        """LLM-based inference of relations missed by per-chunk extraction."""
        from app.models.graph import GraphRelation

        if len(merged.entities) < 2:
            return []

        entity_lines = [f"- {e.name} ({e.type}): {e.description}" for e in merged.entities]
        existing_lines = [f"- {r.source} → {r.target}: {r.relation}" for r in merged.relations]

        max_entities = 30
        if len(entity_lines) > max_entities:
            entity_lines = entity_lines[:max_entities]
            entity_lines.append(f"... (还有 {len(merged.entities) - max_entities} 个实体未列出)")

        prompt = CROSS_CHUNK_RELATION_PROMPT.format(
            entity_list="\n".join(entity_lines),
            existing_relations="\n".join(existing_lines) if existing_lines else "(无)",
        )

        try:
            messages = [{"role": "user", "content": prompt}]
            response = await llm_client.generate(messages, max_tokens=500)

            response = response.strip()
            if response.startswith("```"):
                response = response.split("\n", 1)[1] if "\n" in response else response[3:]
                response = response.rsplit("```", 1)[0]

            data = json.loads(response)
            new_relations = data.get("relations", [])

            result = []
            seen_keys = set()
            for r in merged.relations:
                seen_keys.add((r.source.lower(), r.target.lower(), r.relation.lower()))

            for r in new_relations:
                key = (
                    r.get("source", "").strip().lower(),
                    r.get("target", "").strip().lower(),
                    r.get("relation", "").strip().lower(),
                )
                if key not in seen_keys and r.get("source") and r.get("target"):
                    seen_keys.add(key)
                    result.append(GraphRelation(
                        source=r["source"].strip(),
                        target=r["target"].strip(),
                        relation=r.get("relation", "").strip(),
                        description=r.get("description", "").strip(),
                    ))

            return result
        except Exception as e:
            logger.warning(f"Cross-chunk relation inference failed: {e}")
            return []


graph_builder = GraphBuilder()
