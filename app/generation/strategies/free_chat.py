"""Free chat generator: answers without document context."""
from typing import AsyncIterator
from app.llm.client import llm_client


FREE_CHAT_SYSTEM = "你是一个友好的 AI 助手。请简洁自然地回答用户的问题。不要提及「参考资料」或「来源」，直接回答即可。"


class FreeChatGenerator:
    async def generate(self, query: str, history_messages: list[dict] | None = None) -> str:
        messages = [{"role": "system", "content": FREE_CHAT_SYSTEM}]
        if history_messages:
            messages.extend(history_messages)
        messages.append({"role": "user", "content": query})
        return await llm_client.generate(messages)

    async def stream_generate(self, query: str, history_messages: list[dict] | None = None) -> AsyncIterator[str]:
        messages = [{"role": "system", "content": FREE_CHAT_SYSTEM}]
        if history_messages:
            messages.extend(history_messages)
        messages.append({"role": "user", "content": query})
        async for chunk in llm_client.stream_generate(messages):
            yield chunk


free_chat_generator = FreeChatGenerator()
