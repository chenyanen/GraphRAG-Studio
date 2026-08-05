from typing import AsyncIterator
from app.llm.client import llm_client
from app.models.response import AssembledContext
from app.generation.prompt_builder import prompt_builder


class DirectGenerator:
    async def generate(self, query: str, context: AssembledContext, history_messages: list[dict] | None = None) -> str:
        messages = prompt_builder.build(query, context, history_messages)
        return await llm_client.generate(messages)

    async def stream_generate(self, query: str, context: AssembledContext, history_messages: list[dict] | None = None) -> AsyncIterator[str]:
        messages = prompt_builder.build(query, context, history_messages)
        async for chunk in llm_client.stream_generate(messages):
            yield chunk


direct_generator = DirectGenerator()
