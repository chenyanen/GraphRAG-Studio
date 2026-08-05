"""Graph visualization API routes."""
import logging
from fastapi import APIRouter, HTTPException, Query, Depends
from app.graph.kuzu_store import kuzu_store, _esc
from app.models.graph import GraphSearchResult, GraphOverview, GraphNeighborResult
from app.api.deps import require_role

logger = logging.getLogger(__name__)
router = APIRouter()


@router.get("/explore")
async def explore_graph(
    kb_id: str = Query(..., description="Knowledge base ID"),
    limit: int = Query(default=50, le=200),
    user: dict = Depends(require_role("admin", "editor", "viewer")),
):
    """Get top entities and their relations for initial graph display."""
    entities = await kuzu_store.get_top_entities(kb_id=kb_id, limit=limit)
    entity_names = [e["name"] for e in entities]
    relations = await kuzu_store.get_top_relations(entity_names, kb_id=kb_id)

    entities_with_docs = await kuzu_store.get_entities_with_docs(entity_names, kb_id=kb_id)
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
    kb_id: str = Query(..., description="Knowledge base ID"),
    limit: int = Query(default=50, le=200),
    user: dict = Depends(require_role("admin", "editor", "viewer")),
):
    """Search entities by keyword, return subgraph."""
    entities = await kuzu_store.search_entities(q, kb_id=kb_id, limit=limit)
    all_relations = []
    seen = set()
    for e in entities[:20]:
        name = e.get("name", "")
        if name:
            neighbors = await kuzu_store.get_neighbors(name, kb_id=kb_id)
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
async def get_entity(
    entity_name: str,
    kb_id: str = Query(..., description="Knowledge base ID"),
    user: dict = Depends(require_role("admin", "editor", "viewer")),
):
    """Get entity detail with relations, documents, and chunks."""
    result = await kuzu_store.get_neighbors(entity_name, kb_id=kb_id)
    if not result["entity"]:
        raise HTTPException(status_code=404, detail="Entity not found")

    doc_info = await kuzu_store.get_doc_ids_for_entity(entity_name, kb_id=kb_id)
    result["entity"]["doc_ids"] = [d["doc_id"] for d in doc_info]
    result["entity"]["doc_titles"] = [d.get("title", "") for d in doc_info]

    chunks = await kuzu_store.get_chunks_for_entity(entity_name, kb_id=kb_id)
    result["chunks"] = chunks[:10]
    return result


@router.get("/neighbors")
async def get_entity_neighbors(
    entity: str = Query(..., description="Entity name"),
    kb_id: str = Query(..., description="Knowledge base ID"),
    hops: int = Query(default=1, ge=1, le=3),
    user: dict = Depends(require_role("admin", "editor", "viewer")),
):
    """Get ego-network for an entity."""
    result = await kuzu_store.get_neighbors(entity, kb_id=kb_id, hops=hops)
    if not result["entity"]:
        raise HTTPException(status_code=404, detail="Entity not found")
    return result


@router.get("/communities")
async def list_communities(
    kb_id: str = Query(..., description="Knowledge base ID"),
    user: dict = Depends(require_role("admin", "editor", "viewer")),
):
    """List all level-0 communities with titles for a KB."""
    all_comms = await kuzu_store.get_all_communities(kb_id=kb_id)
    # Only return level-0 communities that have been summarized
    result = []
    for c in all_comms:
        if c.get("level") != 0 or not c.get("generated"):
            continue
        # Get entity count for this community
        count_rows = await kuzu_store._execute_async(
            f"MATCH (e:Entity)-[:BELONGS_TO]->(c:Community {{id: {c['id']}}}) "
            f"WHERE e.kb_id = '{_esc(kb_id)}' RETURN count(e)"
        )
        entity_count = count_rows[0][0] if count_rows else 0
        result.append({
            "id": c["id"],
            "level": c["level"],
            "title": c.get("title", ""),
            "summary": c.get("summary", ""),
            "entity_count": entity_count,
        })
    result.sort(key=lambda x: x["entity_count"], reverse=True)
    return result


@router.get("/community/{community_id}/subgraph")
async def get_community_subgraph(
    community_id: int,
    kb_id: str = Query(..., description="Knowledge base ID"),
    limit: int = Query(default=100, le=300),
    user: dict = Depends(require_role("admin", "editor", "viewer")),
):
    """Get entities and internal relations for a community as a subgraph."""
    from app.graph.kuzu_store import _entity_key

    # Get community entities (limited)
    entity_rows = await kuzu_store._execute_with_columns(
        f"MATCH (e:Entity)-[:BELONGS_TO]->(c:Community {{id: {community_id}}}) "
        f"WHERE e.kb_id = '{_esc(kb_id)}' "
        f"RETURN e.name AS name, e.type AS type, e.description AS description "
        f"ORDER BY e.frequency DESC LIMIT {limit}"
    )
    if not entity_rows:
        raise HTTPException(status_code=404, detail="Community not found or empty")

    entity_names = [e["name"] for e in entity_rows]
    keys = [_entity_key(n, kb_id) for n in entity_names]
    escaped_keys = ", ".join(f"'{_esc(k)}'" for k in keys)

    # Get internal relations using synthetic keys (same approach as get_top_relations)
    relation_rows = await kuzu_store._execute_with_columns(
        f"MATCH (a:Entity)-[r:RELATED_TO]->(b:Entity) "
        f"WHERE a.name_kb_id IN [{escaped_keys}] AND b.name_kb_id IN [{escaped_keys}] "
        f"RETURN a.name AS source, b.name AS target, r.relation AS relation, "
        f"r.description AS description LIMIT 500"
    )

    return GraphSearchResult(
        entities=entity_rows,
        relations=relation_rows,
        communities=[],
    ).model_dump()


@router.get("/community/{community_id}")
async def get_community(
    community_id: int,
    kb_id: str = Query(..., description="Knowledge base ID"),
    user: dict = Depends(require_role("admin", "editor", "viewer")),
):
    """Get community detail with member entities and child communities."""
    detail = await kuzu_store.get_community_detail(community_id, kb_id=kb_id)
    if not detail:
        raise HTTPException(status_code=404, detail="Community not found")
    return detail


@router.get("/overview")
async def get_overview(
    kb_id: str = Query(..., description="Knowledge base ID"),
    user: dict = Depends(require_role("admin", "editor", "viewer")),
):
    """Get high-level graph statistics."""
    stats = await kuzu_store.get_overview(kb_id=kb_id)
    return GraphOverview(**stats).model_dump()


@router.post("/cleanup-orphans")
async def cleanup_orphan_entities(
    kb_id: str = Query(..., description="Knowledge base ID"),
    force: bool = False,
    user: dict = Depends(require_role("admin")),
):
    """Remove entities with no document or chunk associations."""
    removed = await kuzu_store.cleanup_orphaned_entities(kb_id=kb_id, force=force)
    return {"status": "done", "removed": removed}


@router.post("/fuse-entities")
async def fuse_entities(
    kb_id: str = Query(..., description="Knowledge base ID"),
    user: dict = Depends(require_role("admin")),
):
    """Run global entity fusion: cluster similar entities and merge using LLM disambiguation."""
    from app.graph.fusion import fusion
    result = await fusion.fuse_all_entities(kb_id=kb_id)
    return result


@router.get("/doc/{doc_id}")
async def get_doc_graph(
    doc_id: str,
    kb_id: str = Query(..., description="Knowledge base ID"),
    user: dict = Depends(require_role("admin", "editor", "viewer")),
):
    """Get entity subgraph for a specific document with relations."""
    entities = await kuzu_store.get_entities_for_doc(doc_id, kb_id=kb_id)
    entity_names = [e["name"] for e in entities]

    for e in entities:
        e["doc_ids"] = [doc_id]
        e["doc_titles"] = []

    relations = []
    seen = set()
    for e in entities:
        name = e.get("name", "")
        if name:
            neighbors = await kuzu_store.get_neighbors(name, kb_id=kb_id)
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


@router.post("/sync-embeddings")
async def sync_entity_embeddings(
    kb_id: str = Query(..., description="Knowledge base ID"),
    user: dict = Depends(require_role("admin")),
):
    """Re-sync entity embeddings from Kuzu to Qdrant for a KB.

    Clears stale Qdrant data and re-computes embeddings for all entities in the KB.
    """
    from app.llm.embedder import embedder
    from app.storage.qdrant_store import qdrant_store

    # Get all entities from Kuzu for this KB
    rows = await kuzu_store._execute_async(
        f"MATCH (e:Entity) WHERE e.kb_id = '{_esc(kb_id)}' "
        f"RETURN e.name, e.type, e.description"
    )
    if not rows:
        return {"status": "done", "synced": 0}

    entities = []
    for row in rows:
        entities.append({
            "name": row[0],
            "type": row[1] if len(row) > 1 else "",
            "description": row[2] if len(row) > 2 else "",
        })

    # Clear and re-create collection
    try:
        qdrant_store.client.delete_collection(qdrant_store.ENTITY_COLLECTION)
    except Exception:
        pass
    qdrant_store.ensure_entity_collection()

    # Compute embeddings and upsert in batches
    batch_size = 100
    synced = 0
    for i in range(0, len(entities), batch_size):
        batch = entities[i:i + batch_size]
        texts = [f"{e['name']} | {e['type']} | {e['description']}" for e in batch]
        embeddings = embedder.encode(texts)
        qdrant_store.upsert_entities(batch, embeddings)
        synced += len(batch)

    logger.info(f"Synced {synced} entity embeddings for kb {kb_id}")
    return {"status": "done", "synced": synced}


@router.post("/summarize-communities")
async def summarize_communities_endpoint(
    kb_id: str = Query(..., description="Knowledge base ID"),
    user: dict = Depends(require_role("admin")),
):
    """Re-run community detection and summarization for a KB."""
    from app.graph.community import community_detector
    from app.graph.summarizer import community_summarizer

    # Run community detection on current graph
    graph_data = await kuzu_store.export_graph(kb_id=kb_id)
    communities = community_detector.detect(graph_data)
    if not communities:
        return {"status": "done", "communities": 0, "summarized": 0}

    # Write communities to Kuzu
    await kuzu_store.write_communities(communities, kb_id=kb_id)

    # Generate summaries (writes to Qdrant, updates comm dicts in-place)
    summarized = await community_summarizer.summarize_communities(communities, kuzu_store)

    # Write generated titles/summaries back to Kuzu
    update_queries = []
    for comm in summarized:
        if comm.get("generated"):
            update_queries.append(
                f"MATCH (c:Community {{id: {comm['id']}}}) "
                f"SET c.title = '{_esc(comm.get('title', ''))}', "
                f"c.summary = '{_esc(comm.get('summary', ''))}', "
                f"c.generated = true"
            )
    if update_queries:
        await kuzu_store._execute_batch(update_queries)

    logger.info(f"Re-summarized {len(summarized)} communities for kb {kb_id}")
    return {
        "status": "done",
        "communities": len(communities),
        "summarized": len(summarized),
    }
