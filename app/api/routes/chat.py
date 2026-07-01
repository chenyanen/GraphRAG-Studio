"""Chat API routes with enhanced retrieval, reranking, and hallucination detection."""
import asyncio
import json
import time
import logging
from uuid import UUID
from fastapi import APIRouter
from fastapi.responses import StreamingResponse
from app.models.query import ChatRequest
from app.models.response import ChatResponse
from app.retrieval.recallers.multi_query_recaller import multi_query_recaller
from app.retrieval.fusion.rrf import rrf_fuser
from app.retrieval.context.assembler import context_assembler
from app.retrieval.intent.classifier import intent_classifier
from app.reranking.reranker import cascade_reranker
from app.generation.strategies.direct import direct_generator
from app.generation.strategies.free_chat import free_chat_generator
from app.storage.postgres_store import pg_store
from app.config import settings

# Score threshold: chunks below this after reranking are discarded
RELEVANCE_THRESHOLD = 0.5

logger = logging.getLogger(__name__)
router = APIRouter()


async def get_or_create_session(session_id: str | None) -> UUID:
    """Get existing session or create a new one."""
    if session_id:
        return UUID(session_id)
    session = await pg_store.create_session()
    return session["id"]


async def retrieve_and_rerank(query: str, top_k: int = 3, doc_id: str | None = None):
    """Multi-path retrieval with RRF fusion and reranking."""
    timings = {}

    # Step 1: Multi-Query + Graph recall in parallel
    t0 = time.time()

    text_coro = multi_query_recaller.recall(query, top_k=20, doc_id=doc_id)

    async def _graph_recall():
        if not settings.graph_enabled:
            return [], []
        from app.graph.recall import graph_local_recaller, graph_global_recaller
        graph_local, graph_global = await asyncio.gather(
            graph_local_recaller.recall(query, top_k=settings.graph_local_top_k, doc_id=doc_id),
            graph_global_recaller.recall(query, top_k=settings.graph_global_top_k, doc_id=doc_id),
        )
        return graph_local, graph_global

    text_task = asyncio.ensure_future(text_coro)
    graph_task = asyncio.ensure_future(_graph_recall())

    try:
        (dense_results, bm25_results) = await text_task
    except Exception as e:
        logger.warning(f"Text recall failed: {e}")
        dense_results, bm25_results = [], []

    try:
        graph_local_results, graph_global_results = await graph_task
    except Exception as e:
        logger.warning(f"Graph recall failed, continuing with text-only: {e}")
        graph_local_results, graph_global_results = [], []

    timings["recall"] = round(time.time() - t0, 3)
    logger.info(f"Recall: dense={len(dense_results)}, bm25={len(bm25_results)}, "
                f"graph_local={len(graph_local_results)}, graph_global={len(graph_global_results)}")
    # Log top-3 from each path for debugging
    for path_name, results in [("dense", dense_results), ("bm25", bm25_results),
                                 ("graph_local", graph_local_results), ("graph_global", graph_global_results)]:
        for i, r in enumerate(results[:3]):
            logger.info(f"  [{path_name}]#{i+1} score={r.score:.4f} doc={r.doc_title or r.doc_id[:8]} "
                        f"text={r.text[:120].replace(chr(10),' ')}")

    # Step 2: RRF Fusion (4 paths when graph enabled, 2 paths otherwise)
    t0 = time.time()
    result_lists = [dense_results, bm25_results]
    weights = [1.0, 0.8]
    if graph_local_results or graph_global_results:
        result_lists.extend([graph_local_results, graph_global_results])
        weights.extend([0.6, 0.5])

    fused_results = rrf_fuser.fuse(
        result_lists=result_lists,
        weights=weights,
        top_k=20,
    )
    timings["rrf_fusion"] = round(time.time() - t0, 3)

    # Step 3: Reranking
    t0 = time.time()
    reranked_results = await cascade_reranker.rerank(query, fused_results, top_k=top_k)
    timings["reranking"] = round(time.time() - t0, 3)

    # Step 4: Score threshold filtering
    t0 = time.time()
    filtered = [r for r in reranked_results if r.score >= RELEVANCE_THRESHOLD]
    timings["threshold_filter"] = round(time.time() - t0, 3)

    if not filtered:
        logger.info(f"All chunks below threshold {RELEVANCE_THRESHOLD}, discarding context")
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


@router.post("/")
async def chat(request: ChatRequest):
    """Non-streaming chat endpoint with enhanced retrieval."""
    session_id = await get_or_create_session(request.session_id)
    await pg_store.create_message(session_id, "user", request.query)

    timings = {}

    # Intent detection (pre-retrieval)
    t0 = time.time()
    intent = await intent_classifier.classify(request.query)
    timings["intent"] = round(time.time() - t0, 3)

    if intent == "chitchat":
        # Skip retrieval, free chat
        t0 = time.time()
        answer = await free_chat_generator.generate(request.query)
        timings["generation"] = round(time.time() - t0, 3)
        timings["total"] = round(sum(timings.values()), 3)
        sources_data = []
    else:
        # Knowledge query: retrieval + reranking
        recall_results, retrieve_timings = await retrieve_and_rerank(
            request.query, top_k=request.top_k
        )
        timings.update(retrieve_timings)

        if recall_results:
            # Has relevant context
            t0 = time.time()
            context = await context_assembler.assemble(recall_results)
            timings["context_assembly"] = round(time.time() - t0, 3)

            t0 = time.time()
            answer = await direct_generator.generate(request.query, context)
            timings["generation"] = round(time.time() - t0, 3)
            sources_data = [s.model_dump() for s in context.sources]
        else:
            # No relevant context after threshold filtering
            t0 = time.time()
            answer = await free_chat_generator.generate(request.query)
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
async def chat_stream(request: ChatRequest):
    """Streaming chat endpoint (SSE) with enhanced retrieval."""
    session_id = await get_or_create_session(request.session_id)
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
            async for chunk in free_chat_generator.stream_generate(request.query):
                answer_parts.append(chunk)
                yield f"event: token\ndata: {json.dumps({'text': chunk})}\n\n"
            timings["generation"] = round(time.time() - t0, 3)
            timings["total"] = round(sum(timings.values()), 3)
            sources_data = []
        else:
            # Knowledge query: retrieval + reranking
            recall_results, retrieve_timings = await retrieve_and_rerank(
                request.query, top_k=request.top_k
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
                async for chunk in direct_generator.stream_generate(request.query, context):
                    answer_parts.append(chunk)
                    yield f"event: token\ndata: {json.dumps({'text': chunk})}\n\n"
                timings["generation"] = round(time.time() - t0, 3)
            else:
                # No relevant context after threshold filtering
                yield f"event: source\ndata: {json.dumps([])}\n\n"

                t0 = time.time()
                answer_parts = []
                async for chunk in free_chat_generator.stream_generate(request.query):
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
