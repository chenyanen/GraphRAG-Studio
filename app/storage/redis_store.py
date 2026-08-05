"""Redis cache store for session summaries and context management."""
import logging
import redis.asyncio as redis
from app.config import settings

logger = logging.getLogger(__name__)

SUMMARY_TTL = 86400  # 24 hours


class RedisStore:
    def __init__(self):
        self._client: redis.Redis | None = None

    async def connect(self):
        try:
            self._client = redis.Redis(
                host=settings.redis_host,
                port=settings.redis_port,
                db=settings.redis_db,
                decode_responses=True,
            )
            await self._client.ping()
            logger.info(f"Redis connected: {settings.redis_host}:{settings.redis_port}")
        except Exception as e:
            logger.warning(f"Redis connection failed: {e}. Running without cache.")
            self._client = None

    async def disconnect(self):
        if self._client:
            await self._client.close()
            self._client = None

    def _key(self, session_id: str) -> str:
        return f"session:{session_id}:summary"

    async def get_session_summary(self, session_id: str) -> str | None:
        if not self._client:
            return None
        try:
            return await self._client.get(self._key(session_id))
        except Exception as e:
            logger.warning(f"Redis get failed: {e}")
            return None

    async def set_session_summary(self, session_id: str, summary: str, ttl: int = SUMMARY_TTL):
        if not self._client:
            return
        try:
            await self._client.set(self._key(session_id), summary, ex=ttl)
        except Exception as e:
            logger.warning(f"Redis set failed: {e}")

    async def delete_session_summary(self, session_id: str):
        if not self._client:
            return
        try:
            await self._client.delete(self._key(session_id))
        except Exception as e:
            logger.warning(f"Redis delete failed: {e}")


redis_store = RedisStore()
