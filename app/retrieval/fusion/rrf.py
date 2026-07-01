"""Reciprocal Rank Fusion (RRF) for merging multiple recall results.

RRF combines results from multiple retrieval methods by converting
scores to ranks and then computing a fused score.
"""
from app.models.response import RecallResult


class RRFFuser:
    """Reciprocal Rank Fusion for multi-path retrieval results."""

    def __init__(self, k: int = 60):
        """
        Args:
            k: RRF parameter. Higher k gives more weight to lower-ranked results.
        """
        self.k = k

    def fuse(
        self,
        result_lists: list[list[RecallResult]],
        weights: list[float] | None = None,
        top_k: int = 20,
    ) -> list[RecallResult]:
        """Fuse multiple recall result lists using RRF.

        Args:
            result_lists: List of recall result lists from different methods.
            weights: Optional weights for each result list. Defaults to equal weights.
            top_k: Number of top results to return.

        Returns:
            Fused and re-ranked recall results.
        """
        if not result_lists:
            return []

        if weights is None:
            weights = [1.0] * len(result_lists)

        # Normalize weights
        total_weight = sum(weights)
        weights = [w / total_weight for w in weights]

        # Collect RRF scores per chunk_id
        rrf_scores: dict[str, float] = {}
        chunk_data: dict[str, RecallResult] = {}

        for results, weight in zip(result_lists, weights):
            for rank, result in enumerate(results):
                chunk_id = result.chunk_id
                rrf_score = weight / (self.k + rank + 1)

                if chunk_id in rrf_scores:
                    rrf_scores[chunk_id] += rrf_score
                else:
                    rrf_scores[chunk_id] = rrf_score
                    chunk_data[chunk_id] = result

        # Sort by RRF score
        sorted_items = sorted(rrf_scores.items(), key=lambda x: x[1], reverse=True)

        # Build results
        fused_results = []
        for chunk_id, score in sorted_items[:top_k]:
            result = chunk_data[chunk_id]
            # Update score with RRF score
            fused_result = RecallResult(
                chunk_id=result.chunk_id,
                text=result.text,
                score=score,
                doc_id=result.doc_id,
                page_range=result.page_range,
                heading_hierarchy=result.heading_hierarchy,
                source=f"fused({result.source})",
            )
            fused_results.append(fused_result)

        return fused_results


rrf_fuser = RRFFuser()
