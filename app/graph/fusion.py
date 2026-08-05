"""Entity fusion: embedding-based matching and LLM-based disambiguation."""

import asyncio
import json
import logging
from app.llm.embedder import embedder
from app.llm.client import llm_client
from app.storage.qdrant_store import qdrant_store
from app.graph.kuzu_store import kuzu_store, _entity_key, _esc

logger = logging.getLogger(__name__)

SIMILARITY_THRESHOLD = 0.85
LLM_FUSION_THRESHOLD = 0.70  # Below 0.85 but above 0.70 → ask LLM

FUSION_PROMPT = """你是一个知识图谱实体消歧专家。请判断以下实体对是否指向同一个真实世界实体。

对于每一对实体，结合名称、类型和描述来判断：
- 如果是指同一个实体（即使名称不同），输出 "merge"
- 如果明确是不同实体，输出 "distinct"
- 如果你不确定，输出 "uncertain"

## 实体对列表
{entity_pairs}

## 输出格式
严格按以下 JSON 格式输出，key 使用序号：
{{
  "0": "merge",
  "1": "distinct",
  "2": "uncertain"
}}"""


class EntityFusion:
    """Handles entity matching, deduplication and fusion."""

    async def match_new_entities(self, entities: list[dict], kb_id: str = "") -> dict[str, str]:
        """Match newly extracted entities against existing ones via embeddings.

        Returns mapping: {new_name: canonical_existing_name} for entities to merge.
        """
        if not entities:
            return {}

        # Compute embeddings
        texts = [f"{e['name']} | {e['type']} | {e['description']}" for e in entities]
        try:
            embeddings = embedder.encode(texts)
        except Exception as e:
            logger.warning(f"Entity embedding failed, skipping match: {e}")
            return {}

        # Search Qdrant for each
        name_map = {}
        for e, emb in zip(entities, embeddings):
            try:
                results = qdrant_store.search_similar_entities(emb, top_k=3)
            except Exception:
                continue
            if results and results[0]["score"] >= SIMILARITY_THRESHOLD:
                canonical = results[0]["name"]
                if canonical.lower() != e["name"].lower():
                    # If kb_id specified, verify the canonical entity exists in this KB
                    if kb_id:
                        ek = _entity_key(canonical, kb_id)
                        check = await kuzu_store._execute_async(
                            f"MATCH (e:Entity {{name_kb_id: '{_esc(ek)}'}}) RETURN e.name"
                        )
                        if not check:
                            continue
                    name_map[e["name"]] = canonical
                    logger.info(
                        f"Entity fusion: '{e['name']}' → '{canonical}' "
                        f"(similarity: {results[0]['score']:.3f})"
                    )

        return name_map

    async def fuse_all_entities(self, kb_id: str) -> dict:
        """Global entity fusion for a specific KB: clustering + LLM disambiguation."""
        # 1. Get all entity names from Kuzu for this KB
        rows = await kuzu_store._execute_async(
            f"MATCH (e:Entity) WHERE e.kb_id = '{_esc(kb_id)}' RETURN e.name, e.type, e.description"
        )
        all_entities = []
        for row in (rows or []):
            all_entities.append({"name": row[0], "type": row[1] if len(row) > 1 else "",
                                 "description": row[2] if len(row) > 2 else ""})

        if len(all_entities) < 2:
            return {"status": "done", "merged": 0, "pairs_checked": 0}

        # 2. Ensure all entities are in Qdrant
        texts = [f"{e['name']} | {e['type']} | {e['description']}" for e in all_entities]
        try:
            embeddings = embedder.encode(texts)
        except Exception as e:
            logger.error(f"Failed to embed entities for fusion: {e}")
            return {"status": "error", "message": str(e)}

        qdrant_store.upsert_entities(all_entities, embeddings)

        # 3. For each entity, find similar ones → build candidate pairs
        pairs = []
        seen_pairs = set()
        for e, emb in zip(all_entities, embeddings):
            try:
                results = qdrant_store.search_similar_entities(emb, top_k=6)
            except Exception:
                continue
            for r in results:
                if r["name"] == e["name"]:
                    continue
                if LLM_FUSION_THRESHOLD <= r["score"] < SIMILARITY_THRESHOLD:
                    key = tuple(sorted([e["name"], r["name"]]))
                    if key not in seen_pairs:
                        seen_pairs.add(key)
                        pairs.append({
                            "entity_a": e, "entity_b": {"name": r["name"], "type": r.get("type", ""),
                                                        "description": r.get("description", "")},
                            "score": r["score"],
                        })

        if not pairs:
            logger.info("Entity fusion: no ambiguous pairs found")
            return {"status": "done", "merged": 0, "pairs_checked": 0}

        # 4. Ask LLM to decide on ambiguous pairs (batch up to 20 pairs)
        merged = 0
        for batch_start in range(0, len(pairs), 20):
            batch = pairs[batch_start:batch_start + 20]
            llm_result = await self._ask_llm_fusion(batch)
            merged += await self._execute_merges(llm_result, batch, kb_id)

        logger.info(f"Entity fusion complete: {merged} merges from {len(pairs)} pairs")
        return {"status": "done", "merged": merged, "pairs_checked": len(pairs)}

    async def _ask_llm_fusion(self, pairs: list[dict]) -> dict[str, str]:
        """Ask LLM to decide merge/distinct/uncertain for each pair."""
        pair_lines = []
        for i, p in enumerate(pairs):
            a, b = p["entity_a"], p["entity_b"]
            pair_lines.append(
                f"{i}: "
                f"A(name={a['name']}, type={a['type']}, desc={a['description']}) <-> "
                f"B(name={b['name']}, type={b['type']}, desc={b['description']}) "
                f"[similarity={p['score']:.3f}]"
            )

        prompt = FUSION_PROMPT.format(entity_pairs="\n".join(pair_lines))
        try:
            messages = [{"role": "user", "content": prompt}]
            response = await llm_client.generate(messages, max_tokens=500)
            response = response.strip()
            if response.startswith("```"):
                response = response.split("\n", 1)[1] if "\n" in response else response[3:]
                response = response.rsplit("```", 1)[0]
            return json.loads(response)
        except Exception as e:
            logger.warning(f"LLM fusion failed: {e}")
            return {}

    async def _execute_merges(self, llm_result: dict, pairs: list[dict], kb_id: str) -> int:
        """Execute entity merges in Kuzu based on LLM decisions."""
        merged = 0
        for i_str, decision in llm_result.items():
            try:
                idx = int(i_str)
            except (ValueError, TypeError):
                continue
            if decision != "merge" or idx >= len(pairs):
                continue

            pair = pairs[idx]
            name_a = pair["entity_a"]["name"]
            name_b = pair["entity_b"]["name"]

            freq_a = await self._get_entity_frequency(name_a, kb_id)
            freq_b = await self._get_entity_frequency(name_b, kb_id)

            if freq_a >= freq_b:
                canonical, obsolete = name_a, name_b
            else:
                canonical, obsolete = name_b, name_a

            try:
                ek_canon = _entity_key(canonical, kb_id)
                ek_obs = _entity_key(obsolete, kb_id)

                # Redirect RELATED_TO edges: source
                await kuzu_store._execute_async(
                    f"MATCH (e:Entity {{name_kb_id: '{_esc(ek_obs)}'}})-[r:RELATED_TO]->(t) "
                    f"MATCH (c:Entity {{name_kb_id: '{_esc(ek_canon)}'}}) "
                    f"MERGE (c)-[r2:RELATED_TO]->(t) "
                    f"ON CREATE SET r2.description = r.description, r2.relation = r.relation"
                )
                # Redirect RELATED_TO edges: target
                await kuzu_store._execute_async(
                    f"MATCH (s)-[r:RELATED_TO]->(e:Entity {{name_kb_id: '{_esc(ek_obs)}'}}) "
                    f"MATCH (c:Entity {{name_kb_id: '{_esc(ek_canon)}'}}) "
                    f"MERGE (s)-[r2:RELATED_TO]->(c) "
                    f"ON CREATE SET r2.description = r.description, r2.relation = r.relation"
                )
                # Redirect MENTIONS edges
                await kuzu_store._execute_async(
                    f"MATCH (ch:ChunkNode)-[m:MENTIONS]->(e:Entity {{name_kb_id: '{_esc(ek_obs)}'}}) "
                    f"MATCH (c:Entity {{name_kb_id: '{_esc(ek_canon)}'}}) "
                    f"MERGE (ch)-[m2:MENTIONS]->(c) "
                    f"ON CREATE SET m2.count = m.count, m2.weight = m.weight "
                    f"ON MATCH SET m2.count = m2.count + m.count, m2.weight = m2.weight + m.weight"
                )
                # Redirect BELONGS_TO_DOC edges
                await kuzu_store._execute_async(
                    f"MATCH (e:Entity {{name_kb_id: '{_esc(ek_obs)}'}})-[b:BELONGS_TO_DOC]->(d) "
                    f"MATCH (c:Entity {{name_kb_id: '{_esc(ek_canon)}'}}) "
                    f"MERGE (c)-[b2:BELONGS_TO_DOC]->(d)"
                )
                # Redirect BELONGS_TO edges (community)
                await kuzu_store._execute_async(
                    f"MATCH (e:Entity {{name_kb_id: '{_esc(ek_obs)}'}})-[b:BELONGS_TO]->(comm) "
                    f"MATCH (c:Entity {{name_kb_id: '{_esc(ek_canon)}'}}) "
                    f"MERGE (c)-[b2:BELONGS_TO]->(comm)"
                )

                # Delete the obsolete entity
                await kuzu_store._execute_async(
                    f"MATCH (e:Entity {{name_kb_id: '{_esc(ek_obs)}'}}) DETACH DELETE e"
                )

                qdrant_store.delete_entity(obsolete)

                merged += 1
                logger.info(f"Fusion merged: '{obsolete}' → '{canonical}'")
            except Exception as e:
                logger.warning(f"Failed to merge '{obsolete}' → '{canonical}': {e}")

        return merged

    async def _get_entity_frequency(self, name: str, kb_id: str) -> int:
        """Get entity frequency (number of distinct chunks mentioning it)."""
        ek = _entity_key(name, kb_id)
        rows = await kuzu_store._execute_async(
            f"MATCH (c:ChunkNode)-[:MENTIONS]->(e:Entity {{name_kb_id: '{_esc(ek)}'}}) RETURN count(c)"
        )
        return rows[0][0] if rows else 0


fusion = EntityFusion()
