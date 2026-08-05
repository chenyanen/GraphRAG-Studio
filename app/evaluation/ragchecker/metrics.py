"""Standard IR metrics for retrieval quality evaluation."""
import math
from app.evaluation.ragchecker.models import RetrievalMetrics


def precision_at_k(retrieved_ids: list[str], relevant_ids: set[str], k: int = 0) -> float:
    """Fraction of retrieved items that are relevant."""
    if not retrieved_ids:
        return 0.0
    topk = retrieved_ids[:k] if k > 0 else retrieved_ids
    if not topk:
        return 0.0
    hits = sum(1 for rid in topk if rid in relevant_ids)
    return hits / len(topk)


def recall_at_k(retrieved_ids: list[str], relevant_ids: set[str], k: int = 0) -> float:
    """Fraction of relevant items that are retrieved."""
    if not relevant_ids:
        return 0.0
    topk = retrieved_ids[:k] if k > 0 else retrieved_ids
    hits = sum(1 for rid in topk if rid in relevant_ids)
    return hits / len(relevant_ids)


def mrr(retrieved_ids: list[str], relevant_ids: set[str], k: int = 0) -> float:
    """Mean Reciprocal Rank: 1/rank of first relevant item."""
    topk = retrieved_ids[:k] if k > 0 else retrieved_ids
    for i, rid in enumerate(topk):
        if rid in relevant_ids:
            return 1.0 / (i + 1)
    return 0.0


def ndcg_at_k(retrieved_ids: list[str], relevant_ids: set[str], k: int = 0) -> float:
    """Normalized Discounted Cumulative Gain.

    Relevant items get rel=1, irrelevant get rel=0.
    DCG = sum(rel_i / log2(i+2)) for i in 0..k-1
    NDCG = DCG / IDCG (ideal DCG where all relevant items are ranked first)
    """
    topk = retrieved_ids[:k] if k > 0 else retrieved_ids
    if not topk or not relevant_ids:
        return 0.0

    # DCG
    dcg = 0.0
    for i, rid in enumerate(topk):
        rel = 1.0 if rid in relevant_ids else 0.0
        dcg += rel / math.log2(i + 2)

    # IDCG: ideal ranking puts all relevant items first
    n_relevant = min(len(relevant_ids), len(topk))
    idcg = sum(1.0 / math.log2(i + 2) for i in range(n_relevant))

    if idcg == 0:
        return 0.0
    return dcg / idcg


def compute_retrieval_metrics(
    retrieved_chunk_ids: list[str],
    target_chunk_ids: set[str],
    retrieved_doc_ids: list[str],
    target_doc_ids: set[str],
    k: int = 8,
) -> RetrievalMetrics:
    """Compute all retrieval metrics for a single query.

    Args:
        retrieved_chunk_ids: Ordered list of retrieved chunk IDs (ranked).
        target_chunk_ids: Set of ground truth chunk IDs (1 for Type A, 2-3 for Type B/C).
        retrieved_doc_ids: Ordered list of retrieved doc IDs (ranked).
        target_doc_ids: Set of ground truth doc IDs.
        k: Cutoff for metrics.
    """
    return RetrievalMetrics(
        precision_at_k=round(precision_at_k(retrieved_chunk_ids, target_chunk_ids, k), 4),
        recall_at_k=round(recall_at_k(retrieved_chunk_ids, target_chunk_ids, k), 4),
        mrr=round(mrr(retrieved_chunk_ids, target_chunk_ids, k), 4),
        ndcg_at_k=round(ndcg_at_k(retrieved_chunk_ids, target_chunk_ids, k), 4),
        doc_precision_at_k=round(precision_at_k(retrieved_doc_ids, target_doc_ids, k), 4),
        doc_recall_at_k=round(recall_at_k(retrieved_doc_ids, target_doc_ids, k), 4),
        doc_mrr=round(mrr(retrieved_doc_ids, target_doc_ids, k), 4),
        doc_ndcg_at_k=round(ndcg_at_k(retrieved_doc_ids, target_doc_ids, k), 4),
    )
