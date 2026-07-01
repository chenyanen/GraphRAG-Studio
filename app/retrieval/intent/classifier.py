"""Intent classifier: determines if a query is chitchat or knowledge-seeking."""
import json
import logging
import re
from app.llm.client import llm_client

logger = logging.getLogger(__name__)

# Rule-based patterns for quick classification
CHITCHAT_PATTERNS = [
    # Greetings
    r"^(你好|您好|hi|hello|hey|嗨|早上好|下午好|晚上好|早安|晚安)[!！。.]*$",
    # Thanks / goodbye
    r"^(谢谢|感谢|thanks|thank you|再见|拜拜|bye|goodbye|晚安)[!！。.]*$",
    # Affirmations / short responses
    r"^(好的?|ok|okay|嗯|哦|行|知道了|明白)[!！。.]*$",
]

INTENT_PROMPT = """判断用户问题的类型。

只回复一个 JSON 对象，格式如下：
{{"type": "chitchat"}} 或 {{"type": "knowledge"}}

规则：
- chitchat: 问候、闲聊、感谢、告别等不需要查阅资料的问题
- knowledge: 需要查阅文档资料才能回答的知识类问题

用户问题: {query}

JSON:"""


class IntentClassifier:
    """Classifies queries as chitchat or knowledge-seeking."""

    async def classify(self, query: str) -> str:
        """Returns 'chitchat' or 'knowledge'."""
        query = query.strip()

        # Rule 1: Very short input
        if len(query) < 3:
            logger.info(f"Intent: chitchat (short input: '{query}')")
            return "chitchat"

        # Rule 2: Pattern matching
        for pattern in CHITCHAT_PATTERNS:
            if re.match(pattern, query, re.IGNORECASE):
                logger.info(f"Intent: chitchat (pattern match: '{query}')")
                return "chitchat"

        # Rule 3: LLM classification
        try:
            prompt = INTENT_PROMPT.format(query=query)
            messages = [{"role": "user", "content": prompt}]
            response = await llm_client.generate(messages, max_tokens=200)

            # Strip thinking tags (Qwen3.5 may include <think>...</think>)
            cleaned = re.sub(r'<think>.*?</think>', '', response, flags=re.DOTALL).strip()

            # Try JSON parsing first
            match = re.search(r'\{[^}]+\}', cleaned)
            if match:
                result = json.loads(match.group())
                intent = result.get("type", "knowledge")
                if intent in ("chitchat", "knowledge"):
                    logger.info(f"Intent: {intent} (LLM classification: '{query}')")
                    return intent

            # Fallback: look for keywords in response
            if "chitchat" in cleaned.lower():
                logger.info(f"Intent: chitchat (keyword fallback: '{query}')")
                return "chitchat"
            if "knowledge" in cleaned.lower():
                logger.info(f"Intent: knowledge (keyword fallback: '{query}')")
                return "knowledge"
        except Exception as e:
            logger.warning(f"Intent LLM classification failed: {e}")

        # Default: treat as knowledge query
        logger.info(f"Intent: knowledge (default: '{query}')")
        return "knowledge"


intent_classifier = IntentClassifier()
