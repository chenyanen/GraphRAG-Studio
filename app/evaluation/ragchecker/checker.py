"""Main RAGChecker orchestrator: runs RAG pipeline, computes metrics, evaluates claims."""
import asyncio
import logging
import time

from app.evaluation.ragchecker.models import (
    EvalQuestion, EvalResult, RetrievalMetrics, GenerationMetrics,
)
from app.evaluation.ragchecker.metrics import compute_retrieval_metrics
from app.evaluation.ragchecker.claim_extractor import extract_claims
from app.evaluation.ragchecker.claim_evaluator import evaluate_claims
from app.models.response import RecallResult

logger = logging.getLogger(__name__)


async def run_rag_pipeline(query: str, top_k: int = 15) -> tuple[list[RecallResult], str, dict]:
    """Execute the full RAG pipeline and return (reranked_results, answer, timings).

    Reuses the same pipeline as chat.py: multi_query_recaller -> rrf_fuser -> cascade_reranker -> generator.
    """
    from app.retrieval.recallers.multi_query_recaller import multi_query_recaller
    from app.retrieval.recallers.hyde_recaller import hyde_recaller
    from app.retrieval.fusion.rrf import rrf_fuser
    from app.retrieval.context.assembler import context_assembler
    from app.reranking.reranker import cascade_reranker
    from app.generation.strategies.direct import direct_generator
    from app.config import settings

    timings = {}

    # Recall: multi-query + HyDE in parallel
    t0 = time.time()
    try:
        text_results, hyde_results = await asyncio.gather(
            multi_query_recaller.recall(query, top_k=20),
            hyde_recaller.recall(query, top_k=20),
        )
        dense_results, bm25_results = text_results
    except Exception as e:
        logger.warning(f"Recall failed: {e}")
        dense_results, bm25_results, hyde_results = [], [], []
    timings["recall"] = round(time.time() - t0, 3)

    # RRF Fusion
    t0 = time.time()
    result_lists = [dense_results, bm25_results, hyde_results]
    weights = [1.0, 0.8, 0.7]

    if settings.graph_enabled:
        try:
            from app.graph.recall import graph_local_recaller, graph_global_recaller
            graph_local = await graph_local_recaller.recall(query, top_k=20)
            graph_global = await graph_global_recaller.recall(query, top_k=20)
            if graph_local or graph_global:
                result_lists.extend([graph_local, graph_global])
                weights.extend([0.6, 0.5])
        except Exception:
            pass

    fused = rrf_fuser.fuse(result_lists=result_lists, weights=weights, top_k=30)
    timings["fusion"] = round(time.time() - t0, 3)

    # Rerank
    t0 = time.time()
    reranked = await cascade_reranker.rerank(query, fused, top_k=top_k)
    timings["rerank"] = round(time.time() - t0, 3)

    # Filter by threshold — but only if reranker produced meaningful scores
    # RRF scores are ~0.01, cross-encoder scores are ~0.3-0.9
    # If reranker failed (fallback), scores will be low RRF values — skip filter
    has_real_scores = any(r.score >= 0.1 for r in reranked[:3]) if reranked else False
    if has_real_scores:
        filtered = [r for r in reranked if r.score >= 0.3]
    else:
        filtered = reranked  # Use all reranked results (RRF fallback)

    # Generate answer
    t0 = time.time()
    if filtered:
        context = await context_assembler.assemble(filtered)
        answer = await direct_generator.generate(query, context)
    else:
        answer = "抱歉，根据现有知识库无法找到相关信息回答此问题。"
    timings["generation"] = round(time.time() - t0, 3)
    timings["total"] = round(sum(timings.values()), 3)

    return filtered if filtered else reranked[:top_k], answer, timings


def build_context_text(results: list[RecallResult], max_chunks: int = 5) -> str:
    """Build a context string from retrieval results for faithfulness checking."""
    parts = []
    for i, r in enumerate(results[:max_chunks]):
        parts.append(f"[来源{i+1}] {r.text[:600]}")
    return "\n\n".join(parts)


class RagChecker:
    """Main RAGChecker class: orchestrates evaluation of RAG system."""

    def __init__(self, concurrency: int = 3):
        self.concurrency = concurrency

    async def evaluate_question(self, question_data: dict) -> EvalResult:
        """Evaluate a single question through the full RAG pipeline.

        Args:
            question_data: Dict with keys: question, answer, eval_type, ground_truth, etc.
                          Also supports legacy format with chunk_id, doc_id.

        Returns:
            EvalResult with retrieval metrics, generation metrics, and claim-level results.
        """
        query = question_data["question"]
        ground_truth = question_data["answer"]
        question_type = question_data.get("question_type", "其他")
        eval_type = question_data.get("eval_type", "A")

        # Parse ground truth chunk/doc IDs (new format with fallback to old)
        gt = question_data.get("ground_truth", {})
        target_chunk_ids = set(gt.get("chunk_ids", []))
        target_doc_ids = set(gt.get("doc_ids", []))
        if not target_chunk_ids and "chunk_id" in question_data:
            target_chunk_ids = {question_data["chunk_id"]}
        if not target_doc_ids and "doc_id" in question_data:
            target_doc_ids = {question_data["doc_id"]}

        try:
            # Step 1: Run RAG pipeline
            results, answer, timings = await run_rag_pipeline(query)

            # Step 2: Compute retrieval metrics
            retrieved_chunk_ids = [r.chunk_id for r in results]
            # Deduplicate doc_ids while preserving order (for MRR/NDCG)
            seen_docs = set()
            retrieved_doc_ids = []
            for r in results:
                if r.doc_id not in seen_docs:
                    seen_docs.add(r.doc_id)
                    retrieved_doc_ids.append(r.doc_id)
            retrieval_metrics = compute_retrieval_metrics(
                retrieved_chunk_ids=retrieved_chunk_ids,
                target_chunk_ids=target_chunk_ids,
                retrieved_doc_ids=retrieved_doc_ids,
                target_doc_ids=target_doc_ids,
                k=len(results),
            )

            # Step 3: Extract claims from generated answer
            claims = await extract_claims(answer)

            # Step 4: Build context for faithfulness checking
            context_text = build_context_text(results)

            # Step 5: Evaluate claims
            claim_results = await evaluate_claims(claims, context_text, ground_truth)

            # Step 6: Compute generation metrics
            if claim_results:
                n_faithful = sum(1 for c in claim_results if c.is_faithful)
                n_correct = sum(1 for c in claim_results if c.is_correct)
                n_total = len(claim_results)
                faithfulness = n_faithful / n_total
                correctness = n_correct / n_total
                hallucination_rate = 1.0 - faithfulness

                # Missing rate: extract claims from ground truth, check coverage
                gt_claims = await extract_claims(ground_truth)
                gt_claims = gt_claims[:5]  # Limit to reduce LLM calls
                if gt_claims:
                    n_covered = sum(1 for gc in gt_claims if any(
                        cr.is_correct for cr in claim_results
                        if _claims_overlap(gc.text, cr.claim)
                    ))
                    missing_rate = 1.0 - (n_covered / len(gt_claims))
                else:
                    missing_rate = 0.0
            else:
                faithfulness = 0.0
                correctness = 0.0
                hallucination_rate = 1.0
                missing_rate = 1.0

            generation_metrics = GenerationMetrics(
                faithfulness=round(faithfulness, 4),
                correctness=round(correctness, 4),
                hallucination_rate=round(hallucination_rate, 4),
                missing_rate=round(missing_rate, 4),
            )

            return EvalResult(
                question=query,
                expected_answer=ground_truth,
                actual_answer=answer,
                eval_type=eval_type,
                question_type=question_type,
                retrieval=retrieval_metrics,
                generation=generation_metrics,
                claims=claim_results,
                retrieved_chunk_ids=retrieved_chunk_ids,
                retrieved_doc_ids=retrieved_doc_ids,
                timings=timings,
            )

        except Exception as e:
            logger.error(f"Question evaluation failed: {e}")
            return EvalResult(
                question=query,
                expected_answer=ground_truth,
                actual_answer="",
                eval_type=eval_type,
                question_type=question_type,
                error=str(e),
            )

    async def evaluate_batch(self, questions: list[dict]) -> list[EvalResult]:
        """Evaluate a batch of questions with concurrency control.

        Args:
            questions: List of question data dicts.

        Returns:
            List of EvalResult.
        """
        sem = asyncio.Semaphore(self.concurrency)

        async def _eval(q, idx):
            async with sem:
                result = await self.evaluate_question(q)
                if (idx + 1) % 10 == 0:
                    logger.info(f"RAGChecker progress: {idx + 1}/{len(questions)}")
                return result

        tasks = [_eval(q, i) for i, q in enumerate(questions)]
        return await asyncio.gather(*tasks)

    def compute_summary(self, results: list[EvalResult]) -> dict:
        """Compute aggregate statistics from evaluation results.

        Args:
            results: List of EvalResult.

        Returns:
            Summary dict with aggregated metrics.
        """
        valid = [r for r in results if r.error is None]
        total = len(results)
        n_valid = len(valid)

        if n_valid == 0:
            return {"total": total, "valid": 0, "error": "All evaluations failed"}

        # Retrieval averages
        avg_p = sum(r.retrieval.precision_at_k for r in valid) / n_valid
        avg_r = sum(r.retrieval.recall_at_k for r in valid) / n_valid
        avg_mrr = sum(r.retrieval.mrr for r in valid) / n_valid
        avg_ndcg = sum(r.retrieval.ndcg_at_k for r in valid) / n_valid
        avg_doc_p = sum(r.retrieval.doc_precision_at_k for r in valid) / n_valid
        avg_doc_r = sum(r.retrieval.doc_recall_at_k for r in valid) / n_valid
        avg_doc_mrr = sum(r.retrieval.doc_mrr for r in valid) / n_valid
        avg_doc_ndcg = sum(r.retrieval.doc_ndcg_at_k for r in valid) / n_valid

        # Generation averages
        avg_faith = sum(r.generation.faithfulness for r in valid) / n_valid
        avg_corr = sum(r.generation.correctness for r in valid) / n_valid
        avg_hall = sum(r.generation.hallucination_rate for r in valid) / n_valid
        avg_miss = sum(r.generation.missing_rate for r in valid) / n_valid

        # Timing averages
        avg_recall_t = sum(r.timings.get("recall", 0) for r in valid) / n_valid
        avg_rerank_t = sum(r.timings.get("rerank", 0) for r in valid) / n_valid
        avg_gen_t = sum(r.timings.get("generation", 0) for r in valid) / n_valid
        avg_total_t = sum(r.timings.get("total", 0) for r in valid) / n_valid

        # Per question type
        type_stats = {}
        for r in valid:
            t = r.question_type
            if t not in type_stats:
                type_stats[t] = {
                    "count": 0,
                    "precision_sum": 0, "recall_sum": 0, "mrr_sum": 0,
                    "faithfulness_sum": 0, "correctness_sum": 0,
                }
            type_stats[t]["count"] += 1
            type_stats[t]["precision_sum"] += r.retrieval.precision_at_k
            type_stats[t]["recall_sum"] += r.retrieval.recall_at_k
            type_stats[t]["mrr_sum"] += r.retrieval.mrr
            type_stats[t]["faithfulness_sum"] += r.generation.faithfulness
            type_stats[t]["correctness_sum"] += r.generation.correctness

        type_summary = {}
        for t, s in type_stats.items():
            cnt = s["count"]
            type_summary[t] = {
                "count": cnt,
                "precision": round(s["precision_sum"] / cnt, 4),
                "recall": round(s["recall_sum"] / cnt, 4),
                "mrr": round(s["mrr_sum"] / cnt, 4),
                "faithfulness": round(s["faithfulness_sum"] / cnt, 4),
                "correctness": round(s["correctness_sum"] / cnt, 4),
            }

        # Per eval_type (A/B/C)
        eval_type_stats = {}
        for r in valid:
            et = getattr(r, "eval_type", "A")
            if et not in eval_type_stats:
                eval_type_stats[et] = {
                    "count": 0,
                    "precision_sum": 0, "recall_sum": 0, "mrr_sum": 0,
                    "faithfulness_sum": 0, "correctness_sum": 0, "missing_sum": 0,
                }
            eval_type_stats[et]["count"] += 1
            eval_type_stats[et]["precision_sum"] += r.retrieval.precision_at_k
            eval_type_stats[et]["recall_sum"] += r.retrieval.recall_at_k
            eval_type_stats[et]["mrr_sum"] += r.retrieval.mrr
            eval_type_stats[et]["faithfulness_sum"] += r.generation.faithfulness
            eval_type_stats[et]["correctness_sum"] += r.generation.correctness
            eval_type_stats[et]["missing_sum"] += r.generation.missing_rate

        eval_type_summary = {}
        for et, s in eval_type_stats.items():
            cnt = s["count"]
            eval_type_summary[et] = {
                "count": cnt,
                "precision": round(s["precision_sum"] / cnt, 4),
                "recall": round(s["recall_sum"] / cnt, 4),
                "mrr": round(s["mrr_sum"] / cnt, 4),
                "faithfulness": round(s["faithfulness_sum"] / cnt, 4),
                "correctness": round(s["correctness_sum"] / cnt, 4),
                "missing_rate": round(s["missing_sum"] / cnt, 4),
            }

        return {
            "total": total,
            "valid": n_valid,
            "failed": total - n_valid,
            "retrieval": {
                "chunk_precision@k": round(avg_p, 4),
                "chunk_recall@k": round(avg_r, 4),
                "chunk_mrr": round(avg_mrr, 4),
                "chunk_ndcg@k": round(avg_ndcg, 4),
                "doc_precision@k": round(avg_doc_p, 4),
                "doc_recall@k": round(avg_doc_r, 4),
                "doc_mrr": round(avg_doc_mrr, 4),
                "doc_ndcg@k": round(avg_doc_ndcg, 4),
            },
            "generation": {
                "faithfulness": round(avg_faith, 4),
                "correctness": round(avg_corr, 4),
                "hallucination_rate": round(avg_hall, 4),
                "missing_rate": round(avg_miss, 4),
            },
            "timing": {
                "avg_recall": round(avg_recall_t, 3),
                "avg_rerank": round(avg_rerank_t, 3),
                "avg_generation": round(avg_gen_t, 3),
                "avg_total": round(avg_total_t, 3),
            },
            "by_question_type": type_summary,
            "by_eval_type": eval_type_summary,
        }


def _claims_overlap(claim_a: str, claim_b: str) -> bool:
    """Check if two claims share significant content.

    Uses jieba word segmentation + character n-gram fallback.
    """
    from app.utils.text import claims_overlap
    return claims_overlap(claim_a, claim_b)
