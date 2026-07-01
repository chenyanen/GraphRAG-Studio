"""Query analysis: intent detection, rewrite, and entity extraction.

Analyzes user queries to improve retrieval quality by understanding
intent and generating better search queries.
"""
import json
import logging
from app.models.query import QuerySignals
from app.llm.client import llm_client

logger = logging.getLogger(__name__)

ANALYSIS_PROMPT = """你是一个查询分析专家。请分析以下用户查询，提取关键信息。

## 用户查询
{query}

## 输出要求
请严格按以下 JSON 格式输出，不要输出其他内容：
{{
  "intent": "查询意图，可选值：precise(精确查询)/fuzzy(模糊查询)/comparison(对比查询)/summary(总结查询)/locating(定位查询)",
  "rewrites": ["改写后的查询1", "改写后的查询2"],
  "keywords": ["关键词1", "关键词2", "关键词3"],
  "entities": [
    {{"name": "实体名", "type": "实体类型(人名/地名/组织/时间/数字/其他)"}}
  ]
}}"""


class QueryAnalyzer:
    """Analyze queries for intent, rewrite, and entities."""

    async def analyze(self, query: str) -> QuerySignals:
        """Analyze a query and return signals for retrieval."""
        try:
            prompt = ANALYSIS_PROMPT.format(query=query)
            messages = [{"role": "user", "content": prompt}]
            response = await llm_client.generate(messages, max_tokens=500)

            # Parse JSON response
            response = response.strip()
            if response.startswith("```"):
                response = response.split("\n", 1)[1] if "\n" in response else response[3:]
                response = response.rsplit("```", 1)[0]

            data = json.loads(response)
            return QuerySignals(
                original=query,
                intent=data.get("intent", "fuzzy"),
                rewrites=data.get("rewrites", [])[:3],
                entities=data.get("entities", [])[:5],
            )
        except Exception as e:
            logger.warning(f"Query analysis failed: {e}")
            return QuerySignals(original=query)


query_analyzer = QueryAnalyzer()
