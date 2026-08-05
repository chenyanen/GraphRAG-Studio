from contextlib import asynccontextmanager
import asyncio
import logging
from datetime import datetime, timedelta
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.config import settings, ensure_dirs
from app.storage.postgres_store import pg_store
from app.storage.qdrant_store import qdrant_store
from app.storage.redis_store import redis_store

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(name)s] %(levelname)s: %(message)s")
logger = logging.getLogger(__name__)


async def _midnight_fusion_loop():
    """Run entity fusion at midnight every day."""
    while True:
        now = datetime.now()
        midnight = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        wait_seconds = (midnight - now).total_seconds()
        logger.info(f"Next entity fusion scheduled at {midnight.isoformat()} ({wait_seconds:.0f}s from now)")
        await asyncio.sleep(wait_seconds)

        try:
            from app.graph.fusion import fusion
            result = await fusion.fuse_all_entities()
            logger.info(f"Midnight entity fusion completed: {result}")
        except Exception as e:
            logger.warning(f"Midnight entity fusion failed: {e}")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    ensure_dirs()
    await pg_store.connect()
    await redis_store.connect()
    qdrant_store.connect()
    qdrant_store.ensure_collection()
    qdrant_store.ensure_collection("rag_communities")
    qdrant_store.ensure_entity_collection()

    # Recover documents stuck in transient status (server restart mid-processing)
    for status in ("graph_building", "indexing", "chunking", "parsing"):
        await pg_store.reset_stuck_documents(status)

    if settings.graph_enabled:
        from app.graph.kuzu_store import kuzu_store
        kuzu_store.connect()
        await kuzu_store.ensure_schema()

    # Start midnight fusion scheduler
    fusion_task = asyncio.create_task(_midnight_fusion_loop())

    yield
    # Shutdown
    fusion_task.cancel()
    await redis_store.disconnect()
    if settings.graph_enabled:
        from app.graph.kuzu_store import kuzu_store
        kuzu_store.disconnect()
    await pg_store.disconnect()
    qdrant_store.disconnect()


app = FastAPI(title=settings.project_name, lifespan=lifespan)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Auth middleware
from app.api.middleware.auth import AuthMiddleware  # noqa: E402
app.add_middleware(AuthMiddleware)

# Include routers
from app.api.routes import documents, chat, sessions, graph  # noqa: E402
from app.api.routes import auth, tenants, knowledge_bases  # noqa: E402

app.include_router(auth.router, prefix="/api/auth", tags=["auth"])
app.include_router(tenants.router, prefix="/api/tenants", tags=["tenants"])
app.include_router(knowledge_bases.router, prefix="/api/knowledge-bases", tags=["knowledge-bases"])
app.include_router(documents.router, prefix="/api/documents", tags=["documents"])
app.include_router(chat.router, prefix="/api/chat", tags=["chat"])
app.include_router(sessions.router, prefix="/api/sessions", tags=["sessions"])
app.include_router(graph.router, prefix="/api/graph", tags=["graph"])


@app.get("/health")
async def health():
    return {"status": "ok"}
