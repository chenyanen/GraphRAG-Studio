"""Report generation: JSON output and terminal summary."""
import json
import logging
from pathlib import Path

from app.evaluation.ragchecker.models import EvalResult

logger = logging.getLogger(__name__)


def save_results(results: list[EvalResult], path: str | Path) -> Path:
    """Save evaluation results to JSON file.

    Args:
        results: List of EvalResult.
        path: Output file path.

    Returns:
        Path to saved file.
    """
    path = Path(path)
    data = [r.model_dump() for r in results]
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    logger.info(f"Saved {len(results)} results to {path}")
    return path


def load_results(path: str | Path) -> list[EvalResult]:
    """Load evaluation results from JSON file."""
    path = Path(path)
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return [EvalResult(**r) for r in data]


def print_summary(summary: dict) -> None:
    """Print evaluation summary to terminal.

    Args:
        summary: Output from RagChecker.compute_summary().
    """
    print(f"\n{'='*70}")
    print(f"  RAGChecker Evaluation Report")
    print(f"{'='*70}")
    print(f"  Total: {summary['total']}  |  Valid: {summary['valid']}  |  Failed: {summary['failed']}")

    # Retrieval metrics
    ret = summary["retrieval"]
    print(f"\n  {'─'*66}")
    print(f"  Retrieval Metrics (Chunk-level)")
    print(f"  {'─'*66}")
    print(f"    Precision@K : {ret['chunk_precision@k']:.4f}")
    print(f"    Recall@K    : {ret['chunk_recall@k']:.4f}")
    print(f"    MRR         : {ret['chunk_mrr']:.4f}")
    print(f"    NDCG@K      : {ret['chunk_ndcg@k']:.4f}")

    print(f"\n  Retrieval Metrics (Doc-level)")
    print(f"  {'─'*66}")
    print(f"    Precision@K : {ret['doc_precision@k']:.4f}")
    print(f"    Recall@K    : {ret['doc_recall@k']:.4f}")
    print(f"    MRR         : {ret['doc_mrr']:.4f}")
    print(f"    NDCG@K      : {ret['doc_ndcg@k']:.4f}")

    # Generation metrics
    gen = summary["generation"]
    print(f"\n  {'─'*66}")
    print(f"  Generation Metrics (Claim-level)")
    print(f"  {'─'*66}")
    print(f"    Faithfulness      : {gen['faithfulness']:.4f}  (% claims supported by context)")
    print(f"    Correctness       : {gen['correctness']:.4f}  (% claims matching ground truth)")
    print(f"    Hallucination Rate: {gen['hallucination_rate']:.4f}  (% unsupported claims)")
    print(f"    Missing Rate      : {gen['missing_rate']:.4f}  (% ground truth not covered)")

    # Timing
    t = summary["timing"]
    print(f"\n  {'─'*66}")
    print(f"  Timing (seconds)")
    print(f"  {'─'*66}")
    print(f"    Avg Recall     : {t['avg_recall']:.3f}s")
    print(f"    Avg Rerank     : {t['avg_rerank']:.3f}s")
    print(f"    Avg Generation : {t['avg_generation']:.3f}s")
    print(f"    Avg Total      : {t['avg_total']:.3f}s")

    # Per type
    types = summary.get("by_question_type", {})
    if types:
        print(f"\n  {'─'*66}")
        print(f"  By Question Type")
        print(f"  {'─'*66}")
        print(f"    {'Type':<12} {'Count':>5} {'Prec':>6} {'Recall':>6} {'MRR':>6} {'Faith':>6} {'Corr':>6}")
        print(f"    {'─'*58}")
        for t, s in sorted(types.items()):
            print(f"    {t:<12} {s['count']:>5} {s['precision']:>6.3f} {s['recall']:>6.3f} "
                  f"{s['mrr']:>6.3f} {s['faithfulness']:>6.3f} {s['correctness']:>6.3f}")

    print(f"\n{'='*70}\n")
