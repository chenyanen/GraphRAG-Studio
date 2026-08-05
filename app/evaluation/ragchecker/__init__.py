"""RAGChecker: Claim-level RAG evaluation framework.

Usage:
    from app.evaluation.ragchecker import RagChecker, print_summary

    checker = RagChecker(concurrency=3)
    results = await checker.evaluate_batch(questions)
    summary = checker.compute_summary(results)
    print_summary(summary)
"""
from app.evaluation.ragchecker.checker import RagChecker
from app.evaluation.ragchecker.report import print_summary, save_results, load_results
from app.evaluation.ragchecker.models import (
    EvalQuestion, EvalResult, RetrievalMetrics, GenerationMetrics,
)

__all__ = [
    "RagChecker",
    "print_summary",
    "save_results",
    "load_results",
    "EvalQuestion",
    "EvalResult",
    "RetrievalMetrics",
    "GenerationMetrics",
]
