import hashlib
import httpx
from abc import ABC, abstractmethod
from app.config import settings


class BaseEmbedder(ABC):
    @abstractmethod
    def encode(self, texts: list[str]) -> list[list[float]]:
        pass


class MockEmbedder(BaseEmbedder):
    """Deterministic mock embedder for testing."""

    def encode(self, texts: list[str]) -> list[list[float]]:
        return [self._text_to_vec(text) for text in texts]

    def _text_to_vec(self, text: str) -> list[float]:
        h = hashlib.sha256(text.encode()).hexdigest()
        dim = settings.embedding_dim
        vec = []
        for i in range(dim):
            byte_idx = (i * 2) % len(h)
            val = int(h[byte_idx:byte_idx + 2], 16) / 255.0
            val = val * 2 - 1
            vec.append(val)
        norm = sum(x ** 2 for x in vec) ** 0.5
        if norm > 0:
            vec = [x / norm for x in vec]
        return vec


class OllamaEmbedder(BaseEmbedder):
    """Embedder using Ollama API (local BGE-M3)."""

    def __init__(self, model: str = "bge-m3", base_url: str = "http://localhost:11434"):
        self.model = model
        self.base_url = base_url.rstrip("/")
        self._client = httpx.Client(timeout=120.0)

    def encode(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []

        response = self._client.post(
            f"{self.base_url}/api/embed",
            json={"model": self.model, "input": texts},
        )
        response.raise_for_status()
        data = response.json()
        return data["embeddings"]


class OpenAIEmbedder(BaseEmbedder):
    """Embedder using OpenAI-compatible API (e.g. SiliconFlow, baidu, etc.)."""

    def __init__(self, model: str = "BAAI/bge-m3", base_url: str = "https://api.siliconflow.cn/v1",
                 api_key: str = ""):
        self.model = model
        self.base_url = base_url.rstrip("/")
        self._client = httpx.Client(
            timeout=120.0,
            headers={"Authorization": f"Bearer {api_key}"},
        )

    def encode(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []

        response = self._client.post(
            f"{self.base_url}/embeddings",
            json={"model": self.model, "input": texts},
        )
        response.raise_for_status()
        data = response.json()
        return [item["embedding"] for item in data["data"]]


class EmbedderFactory:
    @staticmethod
    def create(model: str = "mock") -> BaseEmbedder:
        if model == "mock":
            return MockEmbedder()
        if model == "ollama" or model == "bge-m3":
            return OllamaEmbedder(
                model=settings.ollama_embedding_model,
                base_url=settings.ollama_base_url,
            )
        if model == "openai":
            if not settings.openai_embedding_api_key:
                raise ValueError("OPENAI_EMBEDDING_API_KEY is required when embedding_model=openai")
            return OpenAIEmbedder(
                model=settings.openai_embedding_model,
                base_url=settings.openai_embedding_base_url,
                api_key=settings.openai_embedding_api_key,
            )
        raise ValueError(f"Unknown embedder model: {model}")


embedder = EmbedderFactory.create(settings.embedding_model)
