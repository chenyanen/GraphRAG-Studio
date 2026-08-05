"""Document API routes with enhanced chunking and metadata enrichment."""
import asyncio
import logging
import time
from uuid import UUID
from fastapi import APIRouter, UploadFile, File, HTTPException, Query, Depends
from fastapi.responses import FileResponse, StreamingResponse
from app.models.document import ParseMethod, DocumentStatus, DocumentUpdate
from app.models.chunk import ChunkCreate
from app.ingestion.uploader import uploader
from app.extraction.router import extraction_router
from app.chunking.pipeline import chunking_pipeline
from app.chunking.enricher.metadata import metadata_enricher
from app.llm.embedder import embedder
from app.storage.postgres_store import pg_store
from app.storage.qdrant_store import qdrant_store
from app.auth.permissions import require_kb_access, get_accessible_kb_ids
from app.config import settings
from app.api.deps import require_role

logger = logging.getLogger(__name__)
router = APIRouter()


async def _get_doc_for_tenant(doc_id: UUID, tenant_id: str) -> dict:
    """Get a document and verify it belongs to the given tenant."""
    doc = await pg_store.get_document(doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    if doc.get("tenant_id") and str(doc["tenant_id"]) != tenant_id:
        raise HTTPException(status_code=404, detail="Document not found")
    return doc


@router.post("/upload")
async def upload_document(
    file: UploadFile = File(...),
    parse_method: ParseMethod = Query(default=ParseMethod.STANDARD),
    chunk_strategy: str = Query(default="fixed_token", description="Chunking strategy: fixed_token or paragraph"),
    enrich_metadata: bool = Query(default=False, description="Enable LLM metadata enrichment"),
    kb_id: str = Query(..., description="Target knowledge base ID"),
    user: dict = Depends(require_role("admin", "editor")),
):
    """Upload a document, extract content, chunk, and index."""
    if not file.filename:
        raise HTTPException(status_code=400, detail="No file provided")

    # Verify user has editor access to the target KB
    kb = await require_kb_access(UUID(kb_id), user, "editor")

    tenant_id = user["tenant_id"]
    timings = {}

    t0 = time.time()
    content = await file.read()

    try:
        doc_id = await uploader.upload(file.filename, content, parse_method, tenant_id=UUID(tenant_id), kb_id=UUID(kb_id))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    timings["upload"] = round(time.time() - t0, 3)

    try:
        await pg_store.update_document_status(doc_id, DocumentStatus.PARSING)
        doc = await pg_store.get_document(doc_id)

        t0 = time.time()
        blocks = extraction_router.extract(
            doc_id=str(doc_id),
            file_path=doc["file_path"],
            file_type=doc["file_type"],
            parse_method=parse_method,
        )
        timings["extraction"] = round(time.time() - t0, 3)

        await pg_store.update_document_status(doc_id, DocumentStatus.CHUNKING)

        t0 = time.time()
        chunk_dicts = chunking_pipeline.chunk(blocks, strategy=chunk_strategy)
        timings["chunking"] = round(time.time() - t0, 3)

        if not chunk_dicts:
            await pg_store.update_document_status(doc_id, DocumentStatus.FAILED)
            raise HTTPException(
                status_code=422,
                detail="Document produced no text chunks. The file may be a scanned/image-based document with no extractable text.",
            )

        if enrich_metadata and chunk_dicts:
            t0 = time.time()
            texts = [cd["text"] for cd in chunk_dicts]
            enrichments = await metadata_enricher.enrich_batch(texts)
            for cd, enrichment in zip(chunk_dicts, enrichments):
                cd["metadata"]["summary"] = enrichment["summary"]
                cd["metadata"]["keywords"] = enrichment["keywords"]
                cd["metadata"]["questions"] = enrichment["questions"]
            timings["metadata_enrichment"] = round(time.time() - t0, 3)

        chunk_creates = []
        for cd in chunk_dicts:
            chunk_creates.append(ChunkCreate(
                doc_id=doc_id,
                chunk_index=cd["chunk_index"],
                text=cd["text"],
                token_count=cd["token_count"],
                split_strategy=cd["split_strategy"],
                heading_hierarchy=cd.get("heading_hierarchy", []),
                page_range=cd.get("page_range", []),
                block_types=cd.get("block_types", []),
                metadata=cd.get("metadata", {}),
            ))

        t0 = time.time()
        chunk_ids = await pg_store.insert_chunks(chunk_creates)
        timings["pg_insert"] = round(time.time() - t0, 3)

        await pg_store.update_document_status(doc_id, DocumentStatus.INDEXING)

        t0 = time.time()
        texts = [cd["text"] for cd in chunk_dicts]
        vectors = embedder.encode(texts)
        timings["embedding"] = round(time.time() - t0, 3)

        payloads = []
        for i, cd in enumerate(chunk_dicts):
            payload = {
                "doc_id": str(doc_id),
                "tenant_id": tenant_id,
                "kb_id": kb_id,
                "text": cd["text"],
                "chunk_index": cd["chunk_index"],
                "heading_hierarchy": cd.get("heading_hierarchy", []),
                "page_range": cd.get("page_range", []),
                "block_types": cd.get("block_types", []),
                "token_count": cd["token_count"],
            }
            if enrich_metadata:
                payload["summary"] = cd.get("metadata", {}).get("summary", "")
                payload["keywords"] = cd.get("metadata", {}).get("keywords", [])
                payload["questions"] = cd.get("metadata", {}).get("questions", [])
            payloads.append(payload)

        t0 = time.time()
        qdrant_store.upsert_chunks(chunk_ids, vectors, payloads)
        timings["qdrant_upsert"] = round(time.time() - t0, 3)

        await pg_store.update_document_status(doc_id, DocumentStatus.INDEXED, len(chunk_ids))

        timings["total"] = round(sum(timings.values()), 3)
        timings["chunk_count"] = len(chunk_ids)
        timings["block_count"] = len(blocks)
        logger.info(f"Document ingestion timings for {doc_id}: {timings}")

        if settings.graph_enabled:
            asyncio.create_task(_build_graph_background(doc_id, chunk_dicts, chunk_ids, kb_id))

        return {
            "doc_id": str(doc_id),
            "status": "indexed",
            "chunk_count": len(chunk_ids),
            "file_name": file.filename,
            "chunk_strategy": chunk_strategy,
            "metadata_enriched": enrich_metadata,
            "timings": timings,
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.exception(f"Document processing failed for {doc_id}: {e}")
        await pg_store.update_document_status(doc_id, DocumentStatus.FAILED)
        raise HTTPException(status_code=500, detail=f"Processing failed: {str(e)}")


async def _build_graph_background(doc_id, chunk_dicts, chunk_ids, kb_id=""):
    """Build knowledge graph in background after upload response is sent."""
    import time as _time
    try:
        t_total = _time.time()
        await pg_store.update_document_status(doc_id, DocumentStatus.GRAPH_BUILDING)
        doc = await pg_store.get_document(doc_id)
        from app.graph.builder import graph_builder
        result = await graph_builder.build_for_document(
            doc_id, chunk_dicts, chunk_ids,
            doc_title=doc.get("title", str(doc_id)) if doc else str(doc_id),
            kb_id=kb_id,
        )
        result["total_graph_build_time"] = round(_time.time() - t_total, 3)
        logger.info(f"Graph built for doc {doc_id}: {result}")
    except Exception as e:
        logger.warning(f"Graph building failed for doc {doc_id}: {e}")
    finally:
        await pg_store.update_document_status(doc_id, DocumentStatus.INDEXED)


@router.get("/")
async def list_documents(
    limit: int = Query(default=20, le=200),
    offset: int = Query(default=0, ge=0),
    q: str = Query(default="", description="Search keyword (title or file name)"),
    status: str = Query(default="", description="Filter by status"),
    file_type: str = Query(default="", description="Filter by file type"),
    sort_by: str = Query(default="created_at", description="Sort field"),
    order: str = Query(default="desc", description="Sort order: asc or desc"),
    kb_id: str = Query(default="", description="Filter by knowledge base ID"),
    user: dict = Depends(require_role("admin", "editor", "viewer")),
):
    """List documents with search, filter, sort, and pagination."""
    # If specific kb_id requested, verify access; otherwise filter by all accessible
    kb_ids_filter = None
    if kb_id:
        await require_kb_access(UUID(kb_id), user, "viewer")
        kb_ids_filter = [UUID(kb_id)]
    else:
        accessible = await get_accessible_kb_ids(user)
        if accessible:
            kb_ids_filter = accessible

    docs, total = await pg_store.search_documents(
        q=q, status=status, file_type=file_type,
        sort_by=sort_by, order=order,
        limit=limit, offset=offset,
        tenant_id=UUID(user["tenant_id"]),
        kb_ids=kb_ids_filter,
    )
    return {"documents": docs, "total": total, "limit": limit, "offset": offset}


@router.get("/{doc_id}")
async def get_document(doc_id: UUID, user: dict = Depends(require_role("admin", "editor", "viewer"))):
    """Get document details."""
    return await _get_doc_for_tenant(doc_id, user["tenant_id"])


@router.patch("/{doc_id}")
async def update_document(doc_id: UUID, update: DocumentUpdate, user: dict = Depends(require_role("admin", "editor"))):
    """Update document title or metadata."""
    doc = await _get_doc_for_tenant(doc_id, user["tenant_id"])

    if update.title is not None:
        await pg_store.update_document(doc_id, title=update.title)
    if update.metadata is not None:
        await pg_store.update_document(doc_id, metadata=update.metadata)

    return await pg_store.get_document(doc_id)


@router.get("/{doc_id}/download")
async def download_document(doc_id: UUID, user: dict = Depends(require_role("admin", "editor", "viewer"))):
    """Download the original document file."""
    doc = await _get_doc_for_tenant(doc_id, user["tenant_id"])

    import os
    file_path = doc["file_path"]
    if not os.path.isfile(file_path):
        raise HTTPException(status_code=404, detail="File not found on disk")

    return FileResponse(
        path=file_path,
        filename=doc["file_name"],
        media_type="application/octet-stream",
    )


@router.get("/{doc_id}/preview")
async def preview_document(doc_id: UUID, user: dict = Depends(require_role("admin", "editor", "viewer"))):
    """Return document content for frontend preview rendering."""
    doc = await _get_doc_for_tenant(doc_id, user["tenant_id"])

    import os
    file_type = doc["file_type"]
    file_path = doc["file_path"]

    if not os.path.isfile(file_path):
        raise HTTPException(status_code=404, detail="File not found on disk")

    # PDF — tell frontend to use PDF.js via download URL
    if file_type == "pdf":
        return {
            "preview_type": "pdf",
            "content": None,
            "download_url": f"/api/documents/{doc_id}/download",
        }

    # Markdown / TXT — return raw text
    if file_type in ("md", "txt"):
        with open(file_path, "r", encoding="utf-8", errors="replace") as f:
            content = f.read()
        return {
            "preview_type": "text",
            "subtype": file_type,
            "content": content,
            "download_url": f"/api/documents/{doc_id}/download",
        }

    # DOCX / XLSX / CSV / HTML — parse to text blocks then join as HTML
    if file_type in ("docx", "xlsx", "xls", "csv", "html"):
        try:
            blocks = extraction_router.extract(
                doc_id=str(doc_id),
                file_path=file_path,
                file_type=file_type,
                parse_method=ParseMethod.STANDARD,
            )
            # Build HTML from blocks
            html_parts = []
            for b in blocks:
                text = b.content.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
                btype = b.block_type
                if btype == "heading":
                    level = getattr(b, 'level', 2)
                    html_parts.append(f"<h{level}>{text}</h{level}>")
                elif btype == "table":
                    html_parts.append(f"<pre class='table-block'>{text}</pre>")
                elif btype == "code":
                    html_parts.append(f"<pre><code>{text}</code></pre>")
                else:
                    html_parts.append(f"<p>{text}</p>")

            content = "\n".join(html_parts) if html_parts else "<p>No content extracted</p>"
            return {
                "preview_type": "html",
                "subtype": file_type,
                "content": content,
                "download_url": f"/api/documents/{doc_id}/download",
            }
        except Exception as e:
            logger.warning(f"Preview extraction failed for {file_type}: {e}")
            return {
                "preview_type": "text",
                "subtype": file_type,
                "content": f"[Preview not available for {file_type}: {e}]",
                "download_url": f"/api/documents/{doc_id}/download",
            }

    # Unknown — fallback
    return {
        "preview_type": "unsupported",
        "content": f"Preview not supported for .{file_type} files. Please download to view.",
        "download_url": f"/api/documents/{doc_id}/download",
    }


@router.get("/{doc_id}/stats")
async def get_document_stats(doc_id: UUID, user: dict = Depends(require_role("admin", "editor", "viewer"))):
    """Get document chunk statistics."""
    await _get_doc_for_tenant(doc_id, user["tenant_id"])
    stats = await pg_store.get_document_stats(doc_id)
    return stats


@router.post("/{doc_id}/reprocess")
async def reprocess_document(
    doc_id: UUID,
    parse_method: ParseMethod = Query(default=ParseMethod.STANDARD),
    chunk_strategy: str = Query(default="fixed_token"),
    enrich_metadata: bool = Query(default=False),
    user: dict = Depends(require_role("admin", "editor")),
):
    """Re-parse, re-chunk, and re-index an existing document."""
    doc = await _get_doc_for_tenant(doc_id, user["tenant_id"])

    import os
    if not os.path.isfile(doc["file_path"]):
        raise HTTPException(status_code=404, detail="Original file not found on disk")

    try:
        # Delete old chunks and vectors
        old_chunks = await pg_store.get_chunks_by_doc(doc_id)
        old_chunk_ids = [c["id"] for c in old_chunks]
        if old_chunk_ids:
            qdrant_store.delete_by_ids([str(cid) for cid in old_chunk_ids])

        await pg_store.delete_chunks_by_doc(doc_id)
        await pg_store.update_document(doc_id, title=None, metadata=None)  # touch updated_at

        # Delete old graph nodes
        doc_kb_id = str(doc.get("kb_id", "")) if doc.get("kb_id") else ""
        if settings.graph_enabled:
            try:
                from app.graph.kuzu_store import kuzu_store
                await kuzu_store.delete_doc_entities(str(doc_id), kb_id=doc_kb_id)
            except Exception as e:
                logger.warning(f"Graph cleanup failed for reprocess of {doc_id}: {e}")

        # Re-parse
        await pg_store.update_document_status(doc_id, DocumentStatus.PARSING)
        blocks = extraction_router.extract(
            doc_id=str(doc_id),
            file_path=doc["file_path"],
            file_type=doc["file_type"],
            parse_method=parse_method,
        )

        # Re-chunk
        await pg_store.update_document_status(doc_id, DocumentStatus.CHUNKING)
        chunk_dicts = chunking_pipeline.chunk(blocks, strategy=chunk_strategy)

        if not chunk_dicts:
            await pg_store.update_document_status(doc_id, DocumentStatus.FAILED)
            raise HTTPException(
                status_code=422,
                detail="Document produced no text chunks. The file may be a scanned/image-based document with no extractable text.",
            )

        if enrich_metadata and chunk_dicts:
            texts = [cd["text"] for cd in chunk_dicts]
            enrichments = await metadata_enricher.enrich_batch(texts)
            for cd, enrichment in zip(chunk_dicts, enrichments):
                cd["metadata"]["summary"] = enrichment["summary"]
                cd["metadata"]["keywords"] = enrichment["keywords"]
                cd["metadata"]["questions"] = enrichment["questions"]

        chunk_creates = []
        for cd in chunk_dicts:
            chunk_creates.append(ChunkCreate(
                doc_id=doc_id,
                chunk_index=cd["chunk_index"],
                text=cd["text"],
                token_count=cd["token_count"],
                split_strategy=cd["split_strategy"],
                heading_hierarchy=cd.get("heading_hierarchy", []),
                page_range=cd.get("page_range", []),
                block_types=cd.get("block_types", []),
                metadata=cd.get("metadata", {}),
            ))

        chunk_ids = await pg_store.insert_chunks(chunk_creates)

        # Re-embed
        await pg_store.update_document_status(doc_id, DocumentStatus.INDEXING)
        texts = [cd["text"] for cd in chunk_dicts]
        vectors = embedder.encode(texts)

        payloads = []
        for i, cd in enumerate(chunk_dicts):
            payload = {
                "doc_id": str(doc_id),
                "text": cd["text"],
                "chunk_index": cd["chunk_index"],
                "heading_hierarchy": cd.get("heading_hierarchy", []),
                "page_range": cd.get("page_range", []),
                "block_types": cd.get("block_types", []),
                "token_count": cd["token_count"],
            }
            payloads.append(payload)

        qdrant_store.upsert_chunks(chunk_ids, vectors, payloads)

        await pg_store.update_document_status(doc_id, DocumentStatus.INDEXED, len(chunk_ids))

        # Rebuild graph in background (fresh entities, doc links, cross-chunk relations)
        if settings.graph_enabled:
            asyncio.create_task(_build_graph_background(doc_id, chunk_dicts, chunk_ids, doc_kb_id))

        return {
            "doc_id": str(doc_id),
            "status": "indexed",
            "chunk_count": len(chunk_ids),
            "chunk_strategy": chunk_strategy,
            "parse_method": parse_method.value,
        }

    except HTTPException:
        raise
    except Exception as e:
        await pg_store.update_document_status(doc_id, DocumentStatus.FAILED)
        raise HTTPException(status_code=500, detail=f"Re-processing failed: {str(e)}")


@router.get("/{doc_id}/chunks")
async def get_document_chunks(doc_id: UUID, user: dict = Depends(require_role("admin", "editor", "viewer"))):
    """Get all chunks for a document."""
    await _get_doc_for_tenant(doc_id, user["tenant_id"])
    chunks = await pg_store.get_chunks_by_doc(doc_id)
    return {"doc_id": str(doc_id), "chunks": chunks, "total": len(chunks)}


@router.delete("/{doc_id}")
async def delete_document(doc_id: UUID, user: dict = Depends(require_role("admin", "editor"))):
    """Delete a document and its chunks."""
    doc = await _get_doc_for_tenant(doc_id, user["tenant_id"])

    # Delete from Qdrant
    qdrant_store.delete_by_doc_id(str(doc_id))

    # Delete from Kuzu graph
    doc_kb_id = str(doc.get("kb_id", "")) if doc.get("kb_id") else ""
    if settings.graph_enabled:
        try:
            from app.graph.kuzu_store import kuzu_store
            await kuzu_store.delete_doc_entities(str(doc_id), kb_id=doc_kb_id)
        except Exception as e:
            logger.warning(f"Graph cleanup failed for doc {doc_id}: {e}")

    # Delete from PG (cascades to chunks)
    await pg_store.delete_document(doc_id)

    return {"status": "deleted", "doc_id": str(doc_id)}
