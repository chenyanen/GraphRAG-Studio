"""Extract factual claims from answers using LLM."""
import json
import logging
from app.llm.client import llm_client
from app.evaluation.ragchecker.models import Claim

logger = logging.getLogger(__name__)

EXTRACT_PROMPT = """你是一个事实性陈述提取专家。请将以下回答拆分为独立的事实性陈述（claims）。

要求：
1. 每个 claim 应该是一个完整的、独立的事实陈述
2. 保留原文的关键信息，不要过度简化
3. 忽略过渡语句、语气词、连接词
4. 如果回答包含列表，每个列表项作为一个 claim

回答：
{answer}

请严格返回JSON数组格式，每个元素是一个claim字符串。
只返回JSON数组，不要有其他文字。"""


async def extract_claims(answer: str) -> list[Claim]:
    """Extract factual claims from an answer string.

    Args:
        answer: The answer text to extract claims from.

    Returns:
        List of Claim objects.
    """
    if not answer or answer.startswith("抱歉"):
        return []

    prompt = EXTRACT_PROMPT.format(answer=answer[:2000])

    for attempt in range(3):
        try:
            messages = [{"role": "user", "content": prompt}]
            response = await llm_client.generate(messages, max_tokens=1024)
            text = response.strip()

            start = text.find("[")
            end = text.rfind("]")
            if start == -1 or end == -1:
                logger.warning(f"No JSON array in claim extraction (attempt {attempt+1}): {text[:100]}")
                continue

            claims_raw = json.loads(text[start:end + 1])
            claims = [Claim(text=c.strip()) for c in claims_raw if isinstance(c, str) and c.strip()]
            return claims

        except Exception as e:
            logger.warning(f"Claim extraction failed (attempt {attempt+1}): {e}")

    # Fallback: treat the whole answer as one claim
    return [Claim(text=answer[:500])]
