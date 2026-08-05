"""RAG Knowledge Base MCP Server.

Wraps the RAG FastAPI backend as MCP tools for AI agent integration.
"""

import json
import os
from pathlib import Path

import httpx
from mcp.server.fastmcp import FastMCP

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
RAG_API_BASE = os.getenv("RAG_API_BASE", "http://localhost:8000")
_token: str | None = os.getenv("RAG_TOKEN")  # pre-auth via env (optional)

# ---------------------------------------------------------------------------
# MCP Server
# ---------------------------------------------------------------------------
mcp = FastMCP(
    "rag",
    instructions=(
        "RAG Knowledge Base System. Provides document ingestion, retrieval-augmented "
        "generation, knowledge graph exploration, and multi-tenant management. "
        "Call rag_login first to authenticate, then use other tools."
    ),
)

# ---------------------------------------------------------------------------
# HTTP helpers
# ---------------------------------------------------------------------------

def _headers() -> dict[str, str]:
    h = {"Accept": "application/json"}
    if _token:
        h["Authorization"] = f"Bearer {_token}"
    return h


async def _request(
    method: str,
    path: str,
    *,
    json_body: dict | None = None,
    params: dict | None = None,
    files: dict | None = None,
    data: dict | None = None,
) -> dict:
    """Make an authenticated HTTP request to the RAG backend."""
    async with httpx.AsyncClient(base_url=RAG_API_BASE, timeout=120) as client:
        resp = await client.request(
            method,
            path,
            headers=_headers(),
            json=json_body,
            params=params,
            files=files,
            data=data,
        )
        if resp.status_code >= 400:
            return {"error": True, "status": resp.status_code, "detail": resp.text}
        return resp.json()


# ---------------------------------------------------------------------------
# Tools — Auth
# ---------------------------------------------------------------------------

@mcp.tool()
async def rag_login(tenant_name: str, username: str, password: str) -> str:
    """Authenticate with the RAG system and store the JWT token.

    Must be called before using other RAG tools (unless RAG_TOKEN env is set).
    """
    global _token
    result = await _request(
        "POST",
        "/api/auth/login",
        json_body={"tenant_name": tenant_name, "username": username, "password": password},
    )
    if result.get("error"):
        return json.dumps(result, ensure_ascii=False)
    _token = result.get("token")
    user = result.get("user", {})
    return json.dumps(
        {"status": "ok", "user": user, "message": "Login successful. You can now use other RAG tools."},
        ensure_ascii=False,
    )


# ---------------------------------------------------------------------------
# Tools — Knowledge Bases
# ---------------------------------------------------------------------------

@mcp.tool()
async def rag_list_knowledge_bases() -> str:
    """List all knowledge bases accessible to the current user."""
    result = await _request("GET", "/api/knowledge-bases/")
    if isinstance(result, dict) and result.get("error"):
        return json.dumps(result, ensure_ascii=False)
    summary = []
    for kb in result:
        summary.append({
            "id": kb.get("id"),
            "name": kb.get("name"),
            "description": kb.get("description", ""),
            "visibility": kb.get("visibility"),
            "doc_count": kb.get("doc_count", 0),
            "user_role": kb.get("user_role"),
        })
    return json.dumps({"knowledge_bases": summary, "total": len(summary)}, ensure_ascii=False)


@mcp.tool()
async def rag_create_knowledge_base(
    name: str,
    description: str = "",
    visibility: str = "private",
) -> str:
    """Create a new knowledge base.

    Args:
        name: Name of the knowledge base.
        description: Optional description.
        visibility: "shared" or "private" (default: private).
    """
    result = await _request(
        "POST",
        "/api/knowledge-bases/",
        json_body={"name": name, "description": description, "visibility": visibility},
    )
    return json.dumps(result, ensure_ascii=False)


# ---------------------------------------------------------------------------
# Tools — Documents
# ---------------------------------------------------------------------------

@mcp.tool()
async def rag_list_documents(
    kb_id: str,
    q: str = "",
    limit: int = 20,
) -> str:
    """List documents in a knowledge base.

    Args:
        kb_id: Knowledge base ID.
        q: Optional search keyword.
        limit: Max results (default 20).
    """
    params: dict = {"kb_id": kb_id, "limit": limit}
    if q:
        params["q"] = q
    result = await _request("GET", "/api/documents/", params=params)
    if result.get("error"):
        return json.dumps(result, ensure_ascii=False)
    docs = []
    for d in result.get("documents", []):
        docs.append({
            "id": d.get("id"),
            "title": d.get("title"),
            "file_name": d.get("file_name"),
            "file_type": d.get("file_type"),
            "status": d.get("status"),
            "chunk_count": d.get("chunk_count"),
        })
    return json.dumps({"documents": docs, "total": result.get("total", len(docs))}, ensure_ascii=False)


@mcp.tool()
async def rag_upload_document(
    file_path: str,
    kb_id: str,
    chunk_strategy: str = "fixed_token",
    enrich_metadata: bool = False,
) -> str:
    """Upload a document file to a knowledge base for indexing.

    Args:
        file_path: Absolute path to the local file (PDF, DOCX, XLSX, MD, TXT, etc.).
        kb_id: Target knowledge base ID.
        chunk_strategy: "fixed_token" (default) or "paragraph".
        enrich_metadata: Whether to use LLM to enrich chunk metadata (slower).
    """
    p = Path(file_path)
    if not p.exists():
        return json.dumps({"error": True, "detail": f"File not found: {file_path}"}, ensure_ascii=False)

    async with httpx.AsyncClient(base_url=RAG_API_BASE, timeout=300) as client:
        with open(p, "rb") as f:
            resp = await client.post(
                "/api/documents/upload",
                headers=_headers(),
                params={
                    "kb_id": kb_id,
                    "chunk_strategy": chunk_strategy,
                    "enrich_metadata": str(enrich_metadata).lower(),
                },
                files={"file": (p.name, f)},
            )
        if resp.status_code >= 400:
            return json.dumps({"error": True, "status": resp.status_code, "detail": resp.text}, ensure_ascii=False)
        return json.dumps(resp.json(), ensure_ascii=False)


@mcp.tool()
async def rag_get_document_chunks(doc_id: str) -> str:
    """Get all chunks of an indexed document.

    Args:
        doc_id: Document ID.
    """
    result = await _request("GET", f"/api/documents/{doc_id}/chunks")
    if result.get("error"):
        return json.dumps(result, ensure_ascii=False)
    chunks = []
    for c in result.get("chunks", []):
        chunks.append({
            "id": c.get("id"),
            "content": c.get("content", "")[:500],  # truncate for readability
            "page_range": c.get("page_range"),
            "heading": c.get("heading"),
        })
    return json.dumps({"doc_id": doc_id, "chunks": chunks, "total": result.get("total", len(chunks))}, ensure_ascii=False)


# ---------------------------------------------------------------------------
# Tools — Chat / RAG Query
# ---------------------------------------------------------------------------

@mcp.tool()
async def rag_query(
    query: str,
    kb_ids: str = "",
    top_k: int = 15,
    session_id: str = "",
) -> str:
    """Ask a question to the RAG knowledge base and get an answer with sources.

    This is the core RAG tool — it retrieves relevant document chunks and
    generates an answer grounded in the knowledge base.

    Args:
        query: The question to ask.
        kb_ids: Comma-separated knowledge base IDs to search within (empty = all).
        top_k: Number of chunks to retrieve (default 15).
        session_id: Optional session ID for multi-turn conversation.
    """
    body: dict = {"query": query, "top_k": top_k}
    if kb_ids:
        body["kb_ids"] = [x.strip() for x in kb_ids.split(",") if x.strip()]
    if session_id:
        body["session_id"] = session_id

    result = await _request("POST", "/api/chat/", json_body=body)
    if result.get("error"):
        return json.dumps(result, ensure_ascii=False)

    sources = []
    for s in result.get("sources", []):
        sources.append({
            "doc_title": s.get("doc_title", ""),
            "page_range": s.get("page_range", []),
            "score": s.get("score", 0),
        })
    return json.dumps(
        {
            "answer": result.get("answer", ""),
            "sources": sources,
            "session_id": result.get("session_id"),
        },
        ensure_ascii=False,
    )


# ---------------------------------------------------------------------------
# Tools — Sessions
# ---------------------------------------------------------------------------

@mcp.tool()
async def rag_list_sessions() -> str:
    """List chat sessions for the current user."""
    result = await _request("GET", "/api/sessions/")
    if isinstance(result, dict) and result.get("error"):
        return json.dumps(result, ensure_ascii=False)
    sessions = []
    for s in result:
        sessions.append({
            "id": s.get("id"),
            "title": s.get("title"),
            "message_count": s.get("message_count", 0),
            "created_at": str(s.get("created_at", "")),
        })
    return json.dumps({"sessions": sessions, "total": len(sessions)}, ensure_ascii=False)


# ---------------------------------------------------------------------------
# Tools — Knowledge Graph
# ---------------------------------------------------------------------------

@mcp.tool()
async def rag_search_graph(query: str, kb_id: str, limit: int = 20) -> str:
    """Search the knowledge graph for entities matching a keyword.

    Args:
        query: Search keyword to find matching entities.
        kb_id: Knowledge base ID.
        limit: Max results (default 20).
    """
    result = await _request(
        "GET",
        "/api/graph/search",
        params={"q": query, "kb_id": kb_id, "limit": limit},
    )
    if result.get("error"):
        return json.dumps(result, ensure_ascii=False)

    entities = []
    for e in result.get("entities", []):
        entities.append({
            "name": e.get("name"),
            "type": e.get("type"),
            "description": e.get("description", "")[:200],
            "frequency": e.get("frequency"),
        })
    relations = []
    for r in result.get("relations", []):
        relations.append({
            "source": r.get("source"),
            "target": r.get("target"),
            "relation": r.get("relation"),
        })
    return json.dumps(
        {"entities": entities, "relations": relations, "entity_count": len(entities)},
        ensure_ascii=False,
    )


@mcp.tool()
async def rag_explore_graph(kb_id: str, limit: int = 50) -> str:
    """Explore the knowledge graph — get an overview of entities and relations.

    Args:
        kb_id: Knowledge base ID.
        limit: Max entities to return (default 50).
    """
    # Get overview
    overview = await _request("GET", "/api/graph/overview", params={"kb_id": kb_id})
    if overview.get("error"):
        return json.dumps(overview, ensure_ascii=False)

    # Get top entities
    explore = await _request("GET", "/api/graph/explore", params={"kb_id": kb_id, "limit": limit})
    if explore.get("error"):
        return json.dumps(explore, ensure_ascii=False)

    entities = []
    for e in explore.get("entities", []):
        entities.append({
            "name": e.get("name"),
            "type": e.get("type"),
            "frequency": e.get("frequency"),
        })
    return json.dumps(
        {
            "overview": {
                "entity_count": overview.get("entity_count"),
                "relation_count": overview.get("relation_count"),
                "community_count": overview.get("community_count"),
            },
            "top_entities": entities,
        },
        ensure_ascii=False,
    )


# ---------------------------------------------------------------------------
# Resources
# ---------------------------------------------------------------------------

@mcp.resource("rag://health")
async def rag_health() -> str:
    """Check the health status of the RAG backend."""
    async with httpx.AsyncClient(base_url=RAG_API_BASE, timeout=10) as client:
        try:
            resp = await client.get("/health")
            return json.dumps(resp.json(), ensure_ascii=False)
        except Exception as e:
            return json.dumps({"status": "unreachable", "error": str(e)}, ensure_ascii=False)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import uvicorn

    transport = os.getenv("MCP_TRANSPORT", "stdio")
    if transport == "stdio":
        mcp.run(transport="stdio")
    elif transport == "sse":
        host = os.getenv("MCP_HOST", "0.0.0.0")
        port = int(os.getenv("MCP_PORT", "9000"))
        app = mcp.sse_app()
        uvicorn.run(app, host=host, port=port)
    else:
        mcp.run(transport=transport)
