"""Chat API routes with enhanced retrieval, reranking, and hallucination detection."""
import asyncio
import json
import time
import logging
from uuid import UUID
from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from app.models.query import ChatRequest
from app.models.response import ChatResponse
from app.retrieval.recallers.multi_query_recaller import multi_query_recaller
from app.retrieval.recallers.hyde_recaller import hyde_recaller
from app.retrieval.fusion.rrf import rrf_fuser
from app.retrieval.context.assembler import context_assembler
from app.retrieval.intent.classifier import intent_classifier
from app.reranking.reranker import cascade_reranker
from app.generation.strategies.direct import direct_generator
from app.generation.strategies.free_chat import free_chat_generator
from app.context.manager import context_manager
from app.storage.postgres_store import pg_store
from app.auth.permissions import get_accessible_kb_ids, require_kb_access
from app.config import settings
from app.api.deps import require_role

# Score threshold: chunks below this after reranking are discarded
RELEVANCE_THRESHOLD = 0.3

logger = logging.getLogger(__name__)
router = APIRouter()


async def _resolve_kb_ids(requested_kb_ids: list[str] | None, user: dict) -> list[str] | None:
    """Resolve kb_ids from request: validate access or default to all accessible."""
    if requested_kb_ids:
        for kid in requested_kb_ids:
            await require_kb_access(UUID(kid), user, "viewer")
        return requested_kb_ids
    accessible = await get_accessible_kb_ids(user)
    return [str(kid) for kid in accessible] if accessible else None


async def get_or_create_session(session_id: str | None, tenant_id: UUID | None = None) -> UUID:
    """Get existing session or create a new one."""
    if session_id:
        return UUID(session_id)
    session = await pg_store.create_session(tenant_id=tenant_id)
    return session["id"]


async def retrieve_and_rerank(query: str, top_k: int = 3, doc_id: str | None = None, tenant_id: str | None = None, kb_ids: list[str] | None = None):
    """Multi-path retrieval with RRF fusion and reranking."""
    timings = {}

    # Step 1: Multi-Query + Graph recall in parallel
    t0 = time.time()

    async def _text_recall_with_timing():
        t = time.time()
        result = await multi_query_recaller.recall(query, top_k=20, doc_id=doc_id, tenant_id=tenant_id, kb_ids=kb_ids)
        return result, round(time.time() - t, 3)

    async def _hyde_recall_with_timing():
        t = time.time()
        results = await hyde_recaller.recall(query, top_k=20, doc_id=doc_id, tenant_id=tenant_id, kb_ids=kb_ids)
        return results, round(time.time() - t, 3)

    async def _graph_recall_with_timing():
        if not settings.graph_enabled:
            return [], [], [], 0, 0
        from app.graph.recall import graph_local_recaller, graph_global_recaller

        async def _local():
            t = time.time()
            r = await graph_local_recaller.recall(query, top_k=settings.graph_local_top_k, doc_id=doc_id, kb_ids=kb_ids)
            return r, round(time.time() - t, 3)

        async def _global():
            t = time.time()
            r = await graph_global_recaller.recall(query, top_k=settings.graph_global_top_k, doc_id=doc_id, kb_ids=kb_ids)
            return r, round(time.time() - t, 3)

        (graph_local, t_local), (graph_global, t_global) = await asyncio.gather(_local(), _global())
        return graph_local, graph_global, t_local, t_global

    text_task = asyncio.ensure_future(_text_recall_with_timing())
    hyde_task = asyncio.ensure_future(_hyde_recall_with_timing())
    graph_task = asyncio.ensure_future(_graph_recall_with_timing())

    try:
        (text_results, t_text) = await text_task
        dense_results, bm25_results = text_results
        timings["recall_multi_query"] = t_text
        timings["recall_query_expansion"] = getattr(multi_query_recaller, '_last_query_expansion_time', 0)
        timings["recall_dense_bm25_search"] = getattr(multi_query_recaller, '_last_search_time', 0)
    except Exception as e:
        logger.warning(f"Text recall failed: {e}")
        dense_results, bm25_results = [], []
        timings["recall_multi_query"] = 0
        timings["recall_query_expansion"] = 0
        timings["recall_dense_bm25_search"] = 0

    try:
        hyde_results, t_hyde = await hyde_task
        timings["recall_hyde"] = t_hyde
    except Exception as e:
        logger.warning(f"HyDE recall failed: {e}")
        hyde_results = []
        timings["recall_hyde"] = 0

    try:
        from app.graph.recall import graph_local_recaller, graph_global_recaller
        graph_local_results, graph_global_results, t_local, t_global = await graph_task
        timings["recall_graph_local"] = t_local
        timings["recall_graph_global"] = t_global
        timings["recall_graph_entity_extraction"] = getattr(graph_local_recaller, '_last_entity_extraction_time', 0)
        timings["recall_graph_traversal"] = getattr(graph_local_recaller, '_last_graph_traversal_time', 0)
        timings["recall_graph_community_search"] = getattr(graph_global_recaller, '_last_community_search_time', 0)
        timings["recall_graph_chunk_fetch"] = getattr(graph_global_recaller, '_last_chunk_fetch_time', 0)
    except Exception as e:
        logger.warning(f"Graph recall failed, continuing with text-only: {e}")
        graph_local_results, graph_global_results = [], []
        timings["recall_graph_local"] = 0
        timings["recall_graph_global"] = 0
        timings["recall_graph_entity_extraction"] = 0
        timings["recall_graph_traversal"] = 0
        timings["recall_graph_community_search"] = 0
        timings["recall_graph_chunk_fetch"] = 0

    timings["recall"] = round(time.time() - t0, 3)
    logger.info(f"Recall: dense={len(dense_results)}, bm25={len(bm25_results)}, hyde={len(hyde_results)}, "
                f"graph_local={len(graph_local_results)}, graph_global={len(graph_global_results)}")
    # Log top-3 from each path for debugging
    for path_name, results in [("dense", dense_results), ("bm25", bm25_results), ("hyde", hyde_results),
                                 ("graph_local", graph_local_results), ("graph_global", graph_global_results)]:
        for i, r in enumerate(results[:3]):
            logger.info(f"  [{path_name}]#{i+1} score={r.score:.4f} doc={r.doc_title or r.doc_id[:8]} "
                        f"text={r.text[:120].replace(chr(10),' ')}")

    # Step 2: RRF Fusion (5 paths when graph enabled, 3 paths otherwise)
    t0 = time.time()
    result_lists = [dense_results, bm25_results, hyde_results]
    weights = [1.0, 0.8, 0.7]
    if graph_local_results or graph_global_results:
        result_lists.extend([graph_local_results, graph_global_results])
        weights.extend([0.6, 0.5])

    fused_results = rrf_fuser.fuse(
        result_lists=result_lists,
        weights=weights,
        top_k=30,
    )
    timings["rrf_fusion"] = round(time.time() - t0, 3)

    # Step 3: Reranking
    t0 = time.time()
    reranked_results = await cascade_reranker.rerank(query, fused_results, top_k=top_k)
    timings["reranking"] = round(time.time() - t0, 3)
    timings["reranking_prefilter"] = getattr(cascade_reranker, '_last_prefilter_time', 0)
    timings["reranking_cross_encoder"] = getattr(cascade_reranker, '_last_cross_encoder_time', 0)

    # Step 4: Score threshold filtering
    t0 = time.time()
    logger.info(f"Reranked results: {len(reranked_results)} items")
    for i, r in enumerate(reranked_results[:5]):
        logger.info(f"  [reranked]#{i+1} score={r.score:.4f} source={r.source} text={r.text[:80].replace(chr(10),' ')}")
    filtered = [r for r in reranked_results if r.score >= RELEVANCE_THRESHOLD]
    timings["threshold_filter"] = round(time.time() - t0, 3)

    if not filtered:
        logger.info(f"All {len(reranked_results)} chunks below threshold {RELEVANCE_THRESHOLD}, discarding context")
    else:
        logger.info(f"Kept {len(filtered)}/{len(reranked_results)} chunks above threshold")
        for i, r in enumerate(filtered[:5]):
            logger.info(f"  [final]#{i+1} score={r.score:.4f} doc={r.doc_title or r.doc_id[:8]} "
                        f"text={r.text[:120].replace(chr(10),' ')}")

    timings["total_retrieve_rerank"] = round(sum([
        timings["recall"],
        timings["rrf_fusion"],
        timings["reranking"],
        timings["threshold_filter"],
    ]), 3)

    logger.info(f"Retrieve & Rerank timings: {timings}")
    return filtered, timings


async def _maybe_compress(session_id: UUID, message_count: int):
    """Trigger history compression if message count exceeds threshold."""
    if not context_manager.should_compress(message_count):
        return

    # Load all messages and current summary
    all_messages = await pg_store.get_messages_by_session(session_id)
    session = await pg_store.get_session(session_id)
    old_summary = session.get("summary", "") if session else ""

    # Convert to OpenAI format
    messages_for_compress = [
        {"role": m["role"], "content": m["content"]}
        for m in all_messages
        if m["role"] in ("user", "assistant")
    ]

    await context_manager.compress_history(session_id, old_summary, messages_for_compress)


@router.post("/")
async def chat(request: ChatRequest, user: dict = Depends(require_role("admin", "editor", "viewer"))):
    """Non-streaming chat endpoint with enhanced retrieval."""
    tenant_id = user["tenant_id"]
    session_id = await get_or_create_session(request.session_id, tenant_id=UUID(tenant_id))

    # Resolve kb_ids: use provided ones (validated) or default to all accessible
    kb_ids = await _resolve_kb_ids(request.kb_ids, user)

    # Load conversation context (summary + recent messages)
    summary, recent_messages = await context_manager.load_context(session_id)
    history_messages = context_manager.build_history_messages(summary, recent_messages)

    await pg_store.create_message(session_id, "user", request.query)

    timings = {}

    # Intent detection (pre-retrieval)
    t0 = time.time()
    intent = await intent_classifier.classify(request.query)
    timings["intent"] = round(time.time() - t0, 3)

    if intent == "chitchat":
        # Skip retrieval, free chat
        t0 = time.time()
        answer = await free_chat_generator.generate(request.query, history_messages)
        timings["generation"] = round(time.time() - t0, 3)
        timings["total"] = round(sum(timings.values()), 3)
        sources_data = []
    else:
        # Knowledge query: retrieval + reranking
        recall_results, retrieve_timings = await retrieve_and_rerank(
            request.query, top_k=request.top_k, tenant_id=tenant_id, kb_ids=kb_ids,
        )
        timings.update(retrieve_timings)

        if recall_results:
            # Has relevant context
            t0 = time.time()
            context = await context_assembler.assemble(recall_results)
            timings["context_assembly"] = round(time.time() - t0, 3)

            t0 = time.time()
            answer = await direct_generator.generate(request.query, context, history_messages)
            timings["generation"] = round(time.time() - t0, 3)
            sources_data = [s.model_dump() for s in context.sources]
        else:
            # No relevant context after threshold filtering
            t0 = time.time()
            answer = await free_chat_generator.generate(request.query, history_messages)
            timings["generation"] = round(time.time() - t0, 3)
            sources_data = []

        timings["total"] = round(sum([
            timings.get("total_retrieve_rerank", 0),
            timings.get("context_assembly", 0),
            timings.get("generation", 0),
        ]), 3)

    # Save assistant message
    await pg_store.create_message(
        session_id, "assistant", answer,
        sources=sources_data, timings=timings,
    )

    await pg_store.update_session_time(session_id)

    # Auto-generate title from first query
    session = await pg_store.get_session(session_id)
    if session and session["title"] == "新对话":
        title = request.query[:30] + ("..." if len(request.query) > 30 else "")
        await pg_store.update_session_title(session_id, title)

    # Check if history compression is needed (async, don't block response)
    all_messages = await pg_store.get_messages_by_session(session_id)
    asyncio.create_task(_maybe_compress(session_id, len(all_messages)))

    logger.info(f"Chat timings: {timings}")

    return ChatResponse(
        answer=answer,
        sources=sources_data,
        strategy="direct",
        hallucination_score=None,
        timings=timings,
        session_id=str(session_id),
    )


@router.post("/stream")
async def chat_stream(request: ChatRequest, user: dict = Depends(require_role("admin", "editor", "viewer"))):
    """Streaming chat endpoint (SSE) with enhanced retrieval."""
    tenant_id = user["tenant_id"]
    session_id = await get_or_create_session(request.session_id, tenant_id=UUID(tenant_id))

    # Resolve kb_ids
    kb_ids = await _resolve_kb_ids(request.kb_ids, user)

    # Load conversation context (summary + recent messages)
    summary, recent_messages = await context_manager.load_context(session_id)
    history_messages = context_manager.build_history_messages(summary, recent_messages)

    await pg_store.create_message(session_id, "user", request.query)

    async def event_generator():
        timings = {}

        # Intent detection (pre-retrieval)
        t0 = time.time()
        intent = await intent_classifier.classify(request.query)
        timings["intent"] = round(time.time() - t0, 3)

        if intent == "chitchat":
            # Skip retrieval, free chat
            yield f"event: source\ndata: {json.dumps([])}\n\n"

            t0 = time.time()
            answer_parts = []
            async for chunk in free_chat_generator.stream_generate(request.query, history_messages):
                answer_parts.append(chunk)
                yield f"event: token\ndata: {json.dumps({'text': chunk})}\n\n"
            timings["generation"] = round(time.time() - t0, 3)
            timings["total"] = round(sum(timings.values()), 3)
            sources_data = []
        else:
            # Knowledge query: retrieval + reranking
            recall_results, retrieve_timings = await retrieve_and_rerank(
                request.query, top_k=request.top_k, tenant_id=tenant_id, kb_ids=kb_ids,
            )
            timings.update(retrieve_timings)

            if recall_results:
                # Has relevant context
                t0 = time.time()
                context = await context_assembler.assemble(recall_results)
                timings["context_assembly"] = round(time.time() - t0, 3)

                sources_data = [s.model_dump() for s in context.sources]
                yield f"event: source\ndata: {json.dumps(sources_data)}\n\n"

                t0 = time.time()
                answer_parts = []
                async for chunk in direct_generator.stream_generate(request.query, context, history_messages):
                    answer_parts.append(chunk)
                    yield f"event: token\ndata: {json.dumps({'text': chunk})}\n\n"
                timings["generation"] = round(time.time() - t0, 3)
            else:
                # No relevant context after threshold filtering
                yield f"event: source\ndata: {json.dumps([])}\n\n"

                t0 = time.time()
                answer_parts = []
                async for chunk in free_chat_generator.stream_generate(request.query, history_messages):
                    answer_parts.append(chunk)
                    yield f"event: token\ndata: {json.dumps({'text': chunk})}\n\n"
                timings["generation"] = round(time.time() - t0, 3)
                sources_data = []

            timings["total"] = round(sum([
                timings.get("total_retrieve_rerank", 0),
                timings.get("context_assembly", 0),
                timings.get("generation", 0),
            ]), 3)

        # Save assistant message
        full_answer = "".join(answer_parts)
        await pg_store.create_message(
            session_id, "assistant", full_answer,
            sources=sources_data, timings=timings,
        )

        await pg_store.update_session_time(session_id)

        # Auto-generate title from first query
        session = await pg_store.get_session(session_id)
        if session and session["title"] == "新对话":
            title = request.query[:30] + ("..." if len(request.query) > 30 else "")
            await pg_store.update_session_title(session_id, title)

        # Check if history compression is needed (async, don't block response)
        all_messages = await pg_store.get_messages_by_session(session_id)
        asyncio.create_task(_maybe_compress(session_id, len(all_messages)))

        logger.info(f"Stream chat timings: {timings}")

        yield f"event: done\ndata: {json.dumps({'strategy': 'direct', 'hallucination_score': None, 'timings': timings, 'session_id': str(session_id)})}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
