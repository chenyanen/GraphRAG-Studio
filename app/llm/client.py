import json
from abc import ABC, abstractmethod
from typing import AsyncIterator
import httpx
from app.config import settings


class BaseLLMClient(ABC):
    @abstractmethod
    async def generate(self, messages: list[dict], max_tokens: int = 4096) -> str:
        pass

    @abstractmethod
    async def stream_generate(self, messages: list[dict], max_tokens: int = 4096) -> AsyncIterator[str]:
        pass


class MockLLMClient(BaseLLMClient):
    """Mock LLM that returns a template response based on context."""

    async def generate(self, messages: list[dict], max_tokens: int = 4096) -> str:
        context = ""
        query = ""
        for msg in messages:
            if msg["role"] == "user":
                query = msg["content"]
            if "参考资料" in msg.get("content", ""):
                context = msg["content"]

        if context and "来源1" in context:
            return self._generate_from_context(query, context)
        return f"抱歉，我无法根据现有资料回答「{query}」这个问题。"

    async def stream_generate(self, messages: list[dict], max_tokens: int = 4096) -> AsyncIterator[str]:
        response = await self.generate(messages, max_tokens)
        sentences = response.replace("。", "。\n").replace("！", "！\n").replace("？", "？\n").split("\n")
        for sentence in sentences:
            sentence = sentence.strip()
            if sentence:
                yield sentence

    def _generate_from_context(self, query: str, context: str) -> str:
        lines = context.split("\n")
        content_lines = []
        for line in lines:
            line = line.strip()
            if line and not line.startswith("#") and not line.startswith("[来源") and not line.startswith("---"):
                content_lines.append(line)
                if len(content_lines) >= 3:
                    break
        if content_lines:
            answer = "根据参考资料，" + " ".join(content_lines[:2])
            if len(answer) > 200:
                answer = answer[:200] + "..."
            return answer + "\n\n[来源1]"
        return f"根据参考资料，关于「{query}」的信息有限。"


class OllamaLLMClient(BaseLLMClient):
    """LLM client using Ollama API (local Qwen)."""

    def __init__(self, model: str = "qwen3.5:9b", base_url: str = "http://localhost:11434"):
        self.model = model
        self.base_url = base_url.rstrip("/")
        self._client = httpx.AsyncClient(timeout=600.0)

    async def generate(self, messages: list[dict], max_tokens: int = 4096) -> str:
        response = await self._client.post(
            f"{self.base_url}/api/chat",
            json={
                "model": self.model,
                "messages": messages,
                "stream": False,
                "think": False,
                "options": {"num_predict": max_tokens},
            },
        )
        response.raise_for_status()
        data = response.json()
        return data["message"]["content"]

    async def stream_generate(self, messages: list[dict], max_tokens: int = 4096) -> AsyncIterator[str]:
        async with self._client.stream(
            "POST",
            f"{self.base_url}/api/chat",
            json={
                "model": self.model,
                "messages": messages,
                "stream": True,
                "think": False,
                "options": {"num_predict": max_tokens},
            },
        ) as response:
            response.raise_for_status()
            async for line in response.aiter_lines():
                if not line.strip():
                    continue
                try:
                    data = json.loads(line)
                    content = data.get("message", {}).get("content", "")
                    if content:
                        yield content
                except json.JSONDecodeError:
                    continue


class DeepSeekClient(BaseLLMClient):
    """LLM client using DeepSeek API (OpenAI-compatible endpoint)."""

    def __init__(self, model: str = "deepseek-chat", base_url: str = "https://api.deepseek.com/v1",
                 api_key: str = ""):
        self.model = model
        self.base_url = base_url.rstrip("/")
        self._client = httpx.AsyncClient(
            timeout=120.0,
            headers={"Authorization": f"Bearer {api_key}"},
        )

    async def generate(self, messages: list[dict], max_tokens: int = 4096) -> str:
        response = await self._client.post(
            f"{self.base_url}/chat/completions",
            json={
                "model": self.model,
                "messages": messages,
                "max_tokens": max_tokens,
                "temperature": settings.llm_temperature,
            },
        )
        response.raise_for_status()
        data = response.json()
        return data["choices"][0]["message"]["content"]

    async def stream_generate(self, messages: list[dict], max_tokens: int = 4096) -> AsyncIterator[str]:
        async with self._client.stream(
            "POST",
            f"{self.base_url}/chat/completions",
            json={
                "model": self.model,
                "messages": messages,
                "max_tokens": max_tokens,
                "temperature": settings.llm_temperature,
                "stream": True,
            },
        ) as response:
            response.raise_for_status()
            async for line in response.aiter_lines():
                if not line.strip() or line.startswith(": "):
                    continue
                if line.startswith("data: "):
                    line = line[6:]
                if line == "[DONE]":
                    break
                try:
                    data = json.loads(line)
                    choices = data.get("choices", [])
                    if not choices:
                        continue
                    delta = choices[0].get("delta", {})
                    content = delta.get("content", "")
                    if content:
                        yield content
                except (json.JSONDecodeError, IndexError, KeyError):
                    continue


class XiaomiClient(BaseLLMClient):
    """LLM client using Xiaomi MiMo API (OpenAI-compatible endpoint)."""

    def __init__(self, model: str = "mimo-v2.5", base_url: str = "https://token-plan-cn.xiaomimimo.com/v1",
                 api_key: str = ""):
        self.model = model
        self.base_url = base_url.rstrip("/")
        self._client = httpx.AsyncClient(
            timeout=120.0,
            headers={"Authorization": f"Bearer {api_key}"},
        )

    def _build_payload(self, messages: list[dict], max_tokens: int, stream: bool = False) -> dict:
        return {
            "model": self.model,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": settings.llm_temperature,
            "thinking": {"type": "disabled"},
            **({"stream": True} if stream else {}),
        }

    async def generate(self, messages: list[dict], max_tokens: int = 4096) -> str:
        response = await self._client.post(
            f"{self.base_url}/chat/completions",
            json=self._build_payload(messages, max_tokens),
        )
        response.raise_for_status()
        data = response.json()
        return data["choices"][0]["message"]["content"]

    async def stream_generate(self, messages: list[dict], max_tokens: int = 4096) -> AsyncIterator[str]:
        async with self._client.stream(
            "POST",
            f"{self.base_url}/chat/completions",
            json=self._build_payload(messages, max_tokens, stream=True),
        ) as response:
            response.raise_for_status()
            async for line in response.aiter_lines():
                if not line.strip() or line.startswith(": "):
                    continue
                if line.startswith("data: "):
                    line = line[6:]
                if line == "[DONE]":
                    break
                try:
                    data = json.loads(line)
                    choices = data.get("choices", [])
                    if not choices:
                        continue
                    delta = choices[0].get("delta", {})
                    content = delta.get("content", "")
                    if content:
                        yield content
                except (json.JSONDecodeError, IndexError, KeyError):
                    continue


class LLMClientFactory:
    @staticmethod
    def create(provider: str = "mock") -> BaseLLMClient:
        if provider == "mock":
            return MockLLMClient()
        if provider == "ollama":
            return OllamaLLMClient(
                model=settings.ollama_llm_model,
                base_url=settings.ollama_base_url,
            )
        if provider == "deepseek":
            if not settings.deepseek_api_key:
                raise ValueError("DEEPSEEK_API_KEY is required when llm_model=deepseek")
            return DeepSeekClient(
                model=settings.deepseek_model,
                base_url=settings.deepseek_base_url,
                api_key=settings.deepseek_api_key,
            )
        if provider == "xiaomi":
            if not settings.xiaomi_api_key:
                raise ValueError("XIAOMI_API_KEY is required when llm_model=xiaomi")
            return XiaomiClient(
                model=settings.xiaomi_model,
                base_url=settings.xiaomi_base_url,
                api_key=settings.xiaomi_api_key,
            )
        raise ValueError(f"Unknown LLM provider: {provider}. Use 'ollama', 'deepseek', 'xiaomi', or 'mock'.")


llm_client = LLMClientFactory.create(settings.llm_model)
