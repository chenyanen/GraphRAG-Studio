"""Evaluate claims for faithfulness and correctness using LLM.

Batch mode: evaluates all claims in a single LLM call.
"""
import json
import logging
from app.llm.client import llm_client
from app.evaluation.ragchecker.models import Claim, ClaimEvalResult

logger = logging.getLogger(__name__)

MAX_CLAIMS = 5  # Max claims to evaluate per question

BATCH_FAITHFULNESS_PROMPT = """你是一个事实核查专家。请判断以下每条陈述是否能从参考资料中推导出来。

参考资料：
{context}

陈述列表：
{claims_text}

判断标准：
- 如果陈述的核心信息能在参考资料中找到依据，回答 true
- 如果陈述是参考资料的合理推论，回答 true
- 如果陈述包含参考资料中没有的信息，回答 false
- 如果陈述与参考资料矛盾，回答 false

请严格返回JSON数组，每个元素对应一条陈述，格式：{{"faithful": true/false, "reason": "简短理由"}}
只返回JSON数组，不要有其他文字。"""

BATCH_CORRECTNESS_PROMPT = """你是一个答案评估专家。请判断以下每条陈述是否与标准答案中的信息一致。

标准答案：{ground_truth}

陈述列表：
{claims_text}

判断标准：
- 如果陈述的核心信息与标准答案一致，回答 true
- 如果陈述是标准答案的合理补充，回答 true
- 如果陈述与标准答案矛盾或包含错误信息，回答 false
- 如果陈述的信息在标准答案中完全没有提及，回答 false

请严格返回JSON数组，每个元素对应一条陈述，格式：{{"correct": true/false, "reason": "简短理由"}}
只返回JSON数组，不要有其他文字。"""


def _format_claims(claims: list[Claim]) -> str:
    """Format claims as numbered list for prompt."""
    lines = []
    for i, c in enumerate(claims):
        lines.append(f"{i+1}. {c.text[:300]}")
    return "\n".join(lines)


def _parse_bool_array(response: str, key: str, expected_len: int) -> list[bool]:
    """Parse JSON array of {key: bool} from LLM response."""
    text = response.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1] if "\n" in text else text[3:]
        text = text.rsplit("```", 1)[0]

    start = text.find("[")
    end = text.rfind("]")
    if start == -1 or end == -1:
        logger.warning(f"No JSON array found in response: {text[:100]}")
        return [False] * expected_len

    try:
        items = json.loads(text[start:end + 1])
        results = []
        for item in items:
            if isinstance(item, dict):
                results.append(bool(item.get(key, False)))
            else:
                results.append(False)
        # Pad or truncate to expected length
        while len(results) < expected_len:
            results.append(False)
        return results[:expected_len]
    except json.JSONDecodeError:
        logger.warning(f"JSON parse failed: {text[:100]}")
        return [False] * expected_len


async def batch_evaluate_faithfulness(claims: list[Claim], context: str) -> list[bool]:
    """Check faithfulness of all claims in one LLM call."""
    if not claims or not context:
        return [False] * len(claims)

    prompt = BATCH_FAITHFULNESS_PROMPT.format(
        context=context[:3000],
        claims_text=_format_claims(claims),
    )

    for attempt in range(2):
        try:
            response = await llm_client.generate(
                [{"role": "user", "content": prompt}],
                max_tokens=512,
            )
            return _parse_bool_array(response, "faithful", len(claims))
        except Exception as e:
            logger.warning(f"Batch faithfulness eval failed (attempt {attempt+1}): {e}")

    return [False] * len(claims)


async def batch_evaluate_correctness(claims: list[Claim], ground_truth: str) -> list[bool]:
    """Check correctness of all claims in one LLM call."""
    if not claims or not ground_truth:
        return [False] * len(claims)

    prompt = BATCH_CORRECTNESS_PROMPT.format(
        ground_truth=ground_truth[:1500],
        claims_text=_format_claims(claims),
    )

    for attempt in range(2):
        try:
            response = await llm_client.generate(
                [{"role": "user", "content": prompt}],
                max_tokens=512,
            )
            return _parse_bool_array(response, "correct", len(claims))
        except Exception as e:
            logger.warning(f"Batch correctness eval failed (attempt {attempt+1}): {e}")

    return [False] * len(claims)


async def evaluate_claims(
    claims: list[Claim],
    context: str,
    ground_truth: str,
) -> list[ClaimEvalResult]:
    """Evaluate all claims for faithfulness and correctness (batch mode).

    Limits to MAX_CLAIMS and uses 2 LLM calls total instead of 2*N.
    """
    # Limit claims
    claims = claims[:MAX_CLAIMS]
    if not claims:
        return []

    # Batch evaluate in parallel: 1 call for faithfulness, 1 call for correctness
    import asyncio
    faith_results, corr_results = await asyncio.gather(
        batch_evaluate_faithfulness(claims, context),
        batch_evaluate_correctness(claims, ground_truth),
    )

    results = []
    for claim, is_faithful, is_correct in zip(claims, faith_results, corr_results):
        results.append(ClaimEvalResult(
            claim=claim.text,
            is_faithful=is_faithful,
            is_correct=is_correct,
        ))

    return results
