from uuid import UUID
from qdrant_client import QdrantClient
from qdrant_client.models import (
    VectorParams, Distance, PointStruct, Filter,
    FieldCondition, MatchValue, ScrollRequest,
)
from app.config import settings


class QdrantStore:
    def __init__(self):
        self.client: QdrantClient | None = None

    def connect(self):
        self.client = QdrantClient(host=settings.qdrant_host, port=settings.qdrant_port)

    def disconnect(self):
        if self.client:
            self.client.close()

    def ensure_collection(self, collection_name: str | None = None):
        name = collection_name or settings.qdrant_collection
        collections = [c.name for c in self.client.get_collections().collections]
        if name not in collections:
            self.client.create_collection(
                collection_name=name,
                vectors_config={
                    "content": VectorParams(
                        size=settings.embedding_dim,
                        distance=Distance.COSINE,
                    ),
                },
            )

    def upsert_chunks(
        self,
        chunk_ids: list[UUID],
        vectors: list[list[float]],
        payloads: list[dict],
    ):
        points = []
        for chunk_id, vector, payload in zip(chunk_ids, vectors, payloads):
            points.append(PointStruct(
                id=str(chunk_id),
                vector={"content": vector},
                payload=payload,
            ))
        self.client.upsert(
            collection_name=settings.qdrant_collection,
            points=points,
        )

    def search(
        self,
        query_vector: list[float],
        top_k: int = 20,
        doc_id: str | None = None,
        collection_name: str | None = None,
        tenant_id: str | None = None,
        kb_ids: list[str] | None = None,
    ) -> list[dict]:
        coll_name = collection_name or settings.qdrant_collection
        conditions = []
        if doc_id:
            conditions.append(FieldCondition(key="doc_id", match=MatchValue(value=doc_id)))
        if tenant_id:
            conditions.append(FieldCondition(key="tenant_id", match=MatchValue(value=tenant_id)))
        if kb_ids:
            from qdrant_client.models import MatchAny
            conditions.append(FieldCondition(key="kb_id", match=MatchAny(values=kb_ids)))
        query_filter = Filter(must=conditions) if conditions else None

        results = self.client.query_points(
            collection_name=coll_name,
            query=query_vector,
            using="content",
            query_filter=query_filter,
            limit=top_k,
            with_payload=True,
        )

        return [
            {
                "chunk_id": hit.id,
                "score": hit.score,
                **(hit.payload or {}),
            }
            for hit in results.points
        ]

    def delete_by_doc_id(self, doc_id: str):
        self.client.delete(
            collection_name=settings.qdrant_collection,
            points_selector=Filter(must=[
                FieldCondition(key="doc_id", match=MatchValue(value=doc_id))
            ]),
        )

    def delete_by_ids(self, ids: list[str]):
        if not ids:
            return
        self.client.delete(
            collection_name=settings.qdrant_collection,
            points_selector=ids,
        )

    # ── Entity embeddings ──────────────────────────────────────

    ENTITY_COLLECTION = "entity_embeddings"

    def ensure_entity_collection(self):
        """Create entity embeddings collection if it doesn't exist."""
        collections = [c.name for c in self.client.get_collections().collections]
        if self.ENTITY_COLLECTION not in collections:
            self.client.create_collection(
                collection_name=self.ENTITY_COLLECTION,
                vectors_config={
                    "content": VectorParams(
                        size=settings.embedding_dim,
                        distance=Distance.COSINE,
                    ),
                },
            )

    def upsert_entities(self, entities: list[dict], embeddings: list[list[float]]):
        """Upsert entity embeddings for similarity search."""
        points = []
        for e, emb in zip(entities, embeddings):
            name = e["name"]
            points.append(PointStruct(
                id=self._sanitize_id(name),
                vector={"content": emb},
                payload={"name": name, "type": e.get("type", ""), "description": e.get("description", "")},
            ))
        self.client.upsert(
            collection_name=self.ENTITY_COLLECTION,
            points=points,
        )

    def search_similar_entities(self, query_vector: list[float], top_k: int = 3) -> list[dict]:
        """Search for similar entities by embedding. Returns list of {name, score, type, description}."""
        results = self.client.query_points(
            collection_name=self.ENTITY_COLLECTION,
            query=query_vector,
            using="content",
            limit=top_k,
            with_payload=True,
        )
        return [
            {
                "name": hit.payload.get("name", ""),
                "score": hit.score,
                "type": hit.payload.get("type", ""),
                "description": hit.payload.get("description", ""),
            }
            for hit in results.points
        ]

    def delete_entity(self, name: str):
        """Delete a single entity embedding by name."""
        self.client.delete(
            collection_name=self.ENTITY_COLLECTION,
            points_selector=[self._sanitize_id(name)],
        )

    def delete_entities(self, names: list[str]):
        """Delete multiple entity embeddings."""
        if not names:
            return
        self.client.delete(
            collection_name=self.ENTITY_COLLECTION,
            points_selector=[self._sanitize_id(n) for n in names],
        )

    @staticmethod
    def _sanitize_id(name: str) -> str:
        """Convert entity name to a safe Qdrant point ID."""
        import hashlib
        return hashlib.md5(name.encode()).hexdigest()


qdrant_store = QdrantStore()
