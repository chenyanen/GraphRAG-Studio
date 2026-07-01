"""Metadata enrichment using LLM.

Generates summary, keywords, and potential questions for each chunk
to improve retrieval quality.
"""
import json
import logging
from app.llm.client import llm_client

logger = logging.getLogger(__name__)

ENRICH_PROMPT = """你是一个文档分析专家。请为以下文本片段生成元数据。

## 文本片段
{text}

## 输出要求
请严格按以下 JSON 格式输出，不要输出其他内容：
{{
  "summary": "用一句话概括这段内容的核心信息（不超过50字）",
  "keywords": ["关键词1", "关键词2", "关键词3"],
  "questions": ["这段内容能回答的问题1", "这段内容能回答的问题2"]
}}"""


class MetadataEnricher:
    async def enrich(self, text: str) -> dict:
        """Generate metadata for a chunk using LLM."""
        try:
            prompt = ENRICH_PROMPT.format(text=text[:2000])  # Limit input length
            messages = [{"role": "user", "content": prompt}]
            response = await llm_client.generate(messages, max_tokens=500)

            # Parse JSON response
            response = response.strip()
            if response.startswith("```"):
                response = response.split("\n", 1)[1] if "\n" in response else response[3:]
                response = response.rsplit("```", 1)[0]

            data = json.loads(response)
            return {
                "summary": data.get("summary", ""),
                "keywords": data.get("keywords", [])[:5],
                "questions": data.get("questions", [])[:3],
            }
        except Exception as e:
            logger.warning(f"Metadata enrichment failed: {e}")
            return {"summary": "", "keywords": [], "questions": []}

    async def enrich_batch(self, texts: list[str], concurrency: int = 3) -> list[dict]:
        """Enrich multiple chunks with controlled concurrency."""
        import asyncio
        semaphore = asyncio.Semaphore(concurrency)

        async def enrich_one(text: str) -> dict:
            async with semaphore:
                return await self.enrich(text)

        tasks = [enrich_one(text) for text in texts]
        return await asyncio.gather(*tasks)


metadata_enricher = MetadataEnricher()
