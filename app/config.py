from pydantic_settings import BaseSettings
from pathlib import Path


class Settings(BaseSettings):
    # Project
    project_name: str = "RAG Knowledge Base"
    debug: bool = True

    # Storage paths
    upload_dir: Path = Path("data/uploads")
    images_dir: Path = Path("data/images")
    pages_dir: Path = Path("data/pages")

    # PostgreSQL
    pg_host: str = "localhost"
    pg_port: int = 5433
    pg_user: str = "rag"
    pg_password: str = "rag123"
    pg_db: str = "rag"

    @property
    def pg_dsn(self) -> str:
        return f"postgresql://{self.pg_user}:{self.pg_password}@{self.pg_host}:{self.pg_port}/{self.pg_db}"

    @property
    def pg_async_dsn(self) -> str:
        return f"postgresql+asyncpg://{self.pg_user}:{self.pg_password}@{self.pg_host}:{self.pg_port}/{self.pg_db}"

    # Qdrant
    qdrant_host: str = "localhost"
    qdrant_port: int = 6333
    qdrant_collection: str = "rag_chunks"

    # Embedding
    embedding_model: str = "ollama"  # "mock" | "ollama" | "openai"
    embedding_dim: int = 1024
    ollama_base_url: str = "http://localhost:11434"
    ollama_embedding_model: str = "bge-m3"
    ollama_llm_model: str = "qwen3.5:27b"

    # OpenAI-compatible embedding API (e.g. SiliconFlow, baidu, etc.)
    openai_embedding_api_key: str = ""
    openai_embedding_base_url: str = "https://api.siliconflow.cn/v1"
    openai_embedding_model: str = "BAAI/bge-m3"

    # Chunking
    default_chunk_size: int = 512
    default_chunk_overlap: int = 64

    # Retrieval
    retrieval_top_k: int = 20
    rerank_top_k: int = 20

    # Reranker
    reranker_model: str = "BAAI/bge-reranker-v2-m3"
    reranker_base_url: str = "https://api.siliconflow.cn/v1"
    reranker_api_key: str = ""
    reranker_local_url: str = "http://localhost:8001"

    # Generation
    llm_model: str = "ollama"  # "ollama" | "deepseek" | "xiaomi" | "mock"
    llm_max_tokens: int = 4096
    llm_temperature: float = 0.1

    # DeepSeek API (Anthropic-compatible endpoint)
    deepseek_api_key: str = ""
    deepseek_model: str = "deepseek-chat"
    deepseek_base_url: str = "https://api.deepseek.com/v1"

    # Xiaomi MiMo API (OpenAI-compatible endpoint)
    xiaomi_api_key: str = ""
    xiaomi_model: str = "mimo-v2.5-pro"
    xiaomi_base_url: str = "https://token-plan-cn.xiaomimimo.com/v1"

    # MinerU
    mineru_api_url: str = "http://localhost:8888"
    mineru_enabled: bool = True

    # Kuzu Graph Database (this is a file/directory path, must not pre-exist as empty dir)
    kuzu_db_path: Path = Path("data/kuzu_db")

    # GraphRAG
    graph_enabled: bool = True
    graph_entity_extraction_concurrency: int = 10
    graph_community_min_size: int = 5
    graph_community_max_levels: int = 3
    graph_local_top_k: int = 20
    graph_global_top_k: int = 20

    # Redis
    redis_host: str = "localhost"
    redis_port: int = 6379
    redis_db: int = 0

    # Auth
    jwt_secret: str = "change-me-in-production-very-secret-key"

    model_config = {"env_file": ".env"}


settings = Settings()


def ensure_dirs():
    """Create necessary directories."""
    for d in [settings.upload_dir, settings.images_dir, settings.pages_dir]:
        d.mkdir(parents=True, exist_ok=True)
