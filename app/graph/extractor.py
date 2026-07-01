"""Entity and relationship extraction using LLM.

Extracts named entities and their relationships from chunk text
for building the knowledge graph. Uses the existing llm_client singleton.
"""
import asyncio
import json
import logging
import re
from app.llm.client import llm_client
from app.models.graph import GraphEntity, GraphRelation, ExtractedEntities
from app.config import settings

logger = logging.getLogger(__name__)

EXTRACTION_PROMPT = """你是一个知识图谱构建专家。请从以下文本中提取所有重要实体及其关系。

## 文本
{text}

## 提取规则
1. 实体类型必须是以下之一：PERSON（人物）、ORG（组织）、LOCATION（地点）、EVENT（事件）、CONCEPT（概念）、DATE（时间）、PRODUCT（产品）、METRIC（指标）
2. 实体名称要具体、准确，避免过于宽泛（如"公司"不够具体，应为"阿里巴巴"）
3. 每个实体必须有一个简短描述（20字以内）
4. 关系必须基于文本中明确或隐含的关联，source 和 target 必须是已提取的实体名称
5. 只提取文本中明确出现或高度相关的实体

## 输出格式
严格按以下 JSON 格式输出，不要输出其他任何内容：
{{
  "entities": [
    {{"name": "实体名称", "type": "实体类型", "description": "简短描述"}}
  ],
  "relations": [
    {{"source": "源实体名称", "target": "目标实体名称", "relation": "关系类型", "description": "关系说明"}}
  ]
}}

注意：每段文本提取 3-15 个实体，输出必须是合法 JSON。"""


class EntityExtractor:
    """Extract entities and relationships from text using LLM."""

    def __init__(self, concurrency: int = 2):
        self._semaphore = asyncio.Semaphore(concurrency)

    async def extract(self, text: str) -> ExtractedEntities:
        """Extract entities and relations from a single text chunk."""
        async with self._semaphore:
            return await self._extract_one(text)

    async def extract_batch(self, texts: list[str]) -> list[ExtractedEntities]:
        """Extract entities from multiple texts concurrently."""
        tasks = [self.extract(t) for t in texts]
        return await asyncio.gather(*tasks)

    async def _extract_one(self, text: str) -> ExtractedEntities:
        """Internal: call LLM and parse response for a single text."""
        truncated = text[:2000]
        prompt = EXTRACTION_PROMPT.format(text=truncated)

        try:
            messages = [{"role": "user", "content": prompt}]
            response = await llm_client.generate(messages, max_tokens=3000)

            response = response.strip()
            if response.startswith("```"):
                response = response.split("\n", 1)[1] if "\n" in response else response[3:]
                response = response.rsplit("```", 1)[0]

            data = json.loads(response)
            entities = [
                GraphEntity(
                    name=e.get("name", "").strip(),
                    type=e.get("type", "CONCEPT").upper(),
                    description=e.get("description", "").strip(),
                )
                for e in data.get("entities", [])
                if e.get("name", "").strip()
            ]
            relations = [
                GraphRelation(
                    source=r.get("source", "").strip(),
                    target=r.get("target", "").strip(),
                    relation=r.get("relation", "").strip(),
                    description=r.get("description", "").strip(),
                )
                for r in data.get("relations", [])
                if r.get("source", "").strip() and r.get("target", "").strip()
            ]

            return ExtractedEntities(entities=entities, relations=relations)

        except (json.JSONDecodeError, KeyError) as e:
            logger.warning(f"Entity extraction JSON parse failed: {e}, attempting regex fallback")
            return self._fallback_parse(text[:200])
        except asyncio.TimeoutError:
            logger.warning("Entity extraction timed out (asyncio)")
            return ExtractedEntities()
        except Exception as e:
            logger.warning(f"Entity extraction failed [{type(e).__name__}]: {e}")
            return ExtractedEntities()

    def _fallback_parse(self, text: str) -> ExtractedEntities:
        """Regex-based fallback when JSON parsing fails."""
        entities = []
        patterns = [
            (r'"name"\s*:\s*"([^"]+)"\s*,\s*"type"\s*:\s*"([^"]+)"\s*,\s*"description"\s*:\s*"([^"]*)"', "json_field"),
        ]

        for pattern, _ in patterns:
            matches = re.findall(pattern, text)
            for match in matches:
                if len(match) >= 2:
                    entities.append(GraphEntity(
                        name=match[0].strip(),
                        type=match[1].upper() if len(match) > 1 else "CONCEPT",
                        description=match[2].strip() if len(match) > 2 else "",
                    ))

        return ExtractedEntities(entities=entities, relations=[])


entity_extractor = EntityExtractor(concurrency=settings.graph_entity_extraction_concurrency)
