"""Graph visualization API routes."""
import logging
from fastapi import APIRouter, HTTPException, Query
from app.graph.kuzu_store import kuzu_store
from app.models.graph import GraphSearchResult, GraphOverview, GraphNeighborResult

logger = logging.getLogger(__name__)
router = APIRouter()


@router.get("/explore")
async def explore_graph(
    limit: int = Query(default=50, le=200),
):
    """Get top entities and their relations for initial graph display."""
    entities = await kuzu_store.get_top_entities(limit=limit)
    entity_names = [e["name"] for e in entities]
    relations = await kuzu_store.get_top_relations(entity_names)

    # Enrich entities with document context
    entities_with_docs = await kuzu_store.get_entities_with_docs(entity_names)
    # Build a lookup for quick access
    doc_lookup = {e["name"]: {"doc_ids": e.get("doc_ids", []), "doc_titles": e.get("doc_titles", [])}
                  for e in entities_with_docs}
    for e in entities:
        name = e["name"]
        e["doc_ids"] = doc_lookup.get(name, {}).get("doc_ids", [])
        e["doc_titles"] = doc_lookup.get(name, {}).get("doc_titles", [])

    return GraphSearchResult(
        entities=entities,
        relations=relations,
        communities=[],
    ).model_dump()


@router.get("/search")
async def search_entities(
    q: str = Query(..., description="Search keyword"),
    limit: int = Query(default=50, le=200),
):
    """Search entities by keyword, return subgraph."""
    entities = await kuzu_store.search_entities(q, limit=limit)
    # For each entity, get its relations
    all_relations = []
    seen = set()
    for e in entities[:20]:  # Limit to avoid explosion
        name = e.get("name", "")
        if name:
            neighbors = await kuzu_store.get_neighbors(name)
            for r in neighbors.get("relations", []):
                key = (r["source"], r["target"], r["relation"])
                if key not in seen:
                    seen.add(key)
                    all_relations.append(r)

    return GraphSearchResult(
        entities=entities,
        relations=all_relations,
        communities=[],
    ).model_dump()


@router.get("/entities/{entity_name:path}")
async def get_entity(entity_name: str):
    """Get entity detail with relations, documents, and chunks."""
    result = await kuzu_store.get_neighbors(entity_name)
    if not result["entity"]:
        raise HTTPException(status_code=404, detail="Entity not found")

    # Add document context
    doc_info = await kuzu_store.get_doc_ids_for_entity(entity_name)
    result["entity"]["doc_ids"] = [d["doc_id"] for d in doc_info]
    result["entity"]["doc_titles"] = [d.get("title", "") for d in doc_info]

    # Add chunks that mention this entity
    chunks = await kuzu_store.get_chunks_for_entity(entity_name)
    result["chunks"] = chunks[:10]  # limit to 10 most relevant
    return result


@router.get("/neighbors")
async def get_entity_neighbors(
    entity: str = Query(..., description="Entity name"),
    hops: int = Query(default=1, ge=1, le=3),
):
    """Get ego-network for an entity."""
    result = await kuzu_store.get_neighbors(entity, hops=hops)
    if not result["entity"]:
        raise HTTPException(status_code=404, detail="Entity not found")
    return result


@router.get("/community/{community_id}")
async def get_community(community_id: int):
    """Get community detail with member entities and child communities."""
    detail = await kuzu_store.get_community_detail(community_id)
    if not detail:
        raise HTTPException(status_code=404, detail="Community not found")
    return detail


@router.get("/overview")
async def get_overview():
    """Get high-level graph statistics."""
    stats = await kuzu_store.get_overview()
    return GraphOverview(**stats).model_dump()


@router.post("/cleanup-orphans")
async def cleanup_orphan_entities(force: bool = False):
    """Remove entities with no document or chunk associations.
    Set force=true to wipe all graph data (use when all documents are gone)."""
    removed = await kuzu_store.cleanup_orphaned_entities(force=force)
    return {"status": "done", "removed": removed}


@router.post("/fuse-entities")
async def fuse_entities():
    """Run global entity fusion: cluster similar entities and merge using LLM disambiguation."""
    from app.graph.fusion import fusion
    result = await fusion.fuse_all_entities()
    return result


@router.get("/doc/{doc_id}")
async def get_doc_graph(doc_id: str):
    """Get entity subgraph for a specific document with relations."""
    entities = await kuzu_store.get_entities_for_doc(doc_id)
    entity_names = [e["name"] for e in entities]

    # Mark all entities as belonging to this document
    for e in entities:
        e["doc_ids"] = [doc_id]
        e["doc_titles"] = []

    # Get relations among these entities
    relations = []
    seen = set()
    for e in entities:
        name = e.get("name", "")
        if name:
            neighbors = await kuzu_store.get_neighbors(name)
            for r in neighbors.get("relations", []):
                key = (r["source"], r["target"], r["relation"])
                if key not in seen:
                    seen.add(key)
                    relations.append(r)

    return GraphSearchResult(
        entities=entities,
        relations=relations,
        communities=[],
    ).model_dump()
