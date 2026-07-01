"""Hallucination detection for generated answers.

Checks if the generated answer is grounded in the provided context.
Returns a hallucination score indicating how much of the answer
is supported by the context.
"""
import json
import logging
from app.llm.client import llm_client

logger = logging.getLogger(__name__)

HALLUCINATION_PROMPT = """你是一个事实核查专家。请判断以下回答是否基于提供的参考资料。

## 参考资料
{context}

## 回答
{answer}

## 输出要求
请严格按以下 JSON 格式输出，不要输出其他内容：
{{
  "hallucination_score": 0.2,
  "supported_claims": ["回答中基于参考资料的陈述1", "陈述2"],
  "unsupported_claims": ["回答中没有依据的陈述1"],
  "analysis": "简要分析"
}}

hallucination_score 范围 0-1：
- 0 表示回答完全基于参考资料
- 1 表示回答完全是幻觉（没有依据）"""


class HallucinationDetector:
    """Detect hallucinations in generated answers."""

    async def detect(
        self,
        answer: str,
        context: str,
    ) -> dict:
        """Detect hallucinations in the answer.

        Returns:
            dict with hallucination_score, supported_claims, unsupported_claims, analysis
        """
        try:
            # Truncate inputs to avoid exceeding context
            truncated_context = context[:3000]
            truncated_answer = answer[:1000]

            prompt = HALLUCINATION_PROMPT.format(
                context=truncated_context,
                answer=truncated_answer,
            )
            messages = [{"role": "user", "content": prompt}]
            response = await llm_client.generate(messages, max_tokens=500)

            # Parse JSON response
            response = response.strip()
            if response.startswith("```"):
                response = response.split("\n", 1)[1] if "\n" in response else response[3:]
                response = response.rsplit("```", 1)[0]

            data = json.loads(response)
            return {
                "hallucination_score": float(data.get("hallucination_score", 0.5)),
                "supported_claims": data.get("supported_claims", []),
                "unsupported_claims": data.get("unsupported_claims", []),
                "analysis": data.get("analysis", ""),
            }
        except Exception as e:
            logger.warning(f"Hallucination detection failed: {e}")
            return {
                "hallucination_score": 0.5,
                "supported_claims": [],
                "unsupported_claims": [],
                "analysis": "检测失败",
            }

    async def quick_check(
        self,
        answer: str,
        sources: list[str],
    ) -> float:
        """Quick hallucination check by verifying source citations.

        Returns a score between 0 and 1 (lower is better).
        """
        if not sources:
            return 0.5

        # Check if answer contains source references
        has_citations = any(f"[来源{i}]" in answer or f"[{i}]" in answer for i in range(1, 10))

        if not has_citations:
            return 0.8  # High hallucination score if no citations

        return 0.2  # Low score if citations present


hallucination_detector = HallucinationDetector()
