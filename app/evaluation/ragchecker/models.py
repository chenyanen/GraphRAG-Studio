"""Data models for RAGChecker evaluation."""
from pydantic import BaseModel, Field


class EvalQuestion(BaseModel):
    """A single evaluation question with ground truth."""
    id: str = ""
    question: str
    answer: str
    eval_type: str = "A"  # A=single-chunk, B=multi-chunk, C=cross-document
    question_type: str = "其他"
    ground_truth_chunk_ids: list[str] = Field(default_factory=list)
    ground_truth_doc_ids: list[str] = Field(default_factory=list)
    # Backward compat aliases
    chunk_id: str = ""
    doc_id: str = ""
    doc_title: str = ""


class Claim(BaseModel):
    """A single factual claim extracted from an answer."""
    text: str


class ClaimEvalResult(BaseModel):
    """Evaluation result for a single claim."""
    claim: str
    is_faithful: bool = Field(description="Supported by retrieved context")
    is_correct: bool = Field(description="Matches ground truth answer")


class RetrievalMetrics(BaseModel):
    """Standard IR metrics for retrieval quality."""
    precision_at_k: float = 0.0
    recall_at_k: float = 0.0
    mrr: float = 0.0
    ndcg_at_k: float = 0.0
    doc_precision_at_k: float = 0.0
    doc_recall_at_k: float = 0.0
    doc_mrr: float = 0.0
    doc_ndcg_at_k: float = 0.0


class GenerationMetrics(BaseModel):
    """Claim-level generation quality metrics."""
    faithfulness: float = Field(default=0.0, description="% of claims supported by context")
    correctness: float = Field(default=0.0, description="% of claims matching ground truth")
    hallucination_rate: float = Field(default=0.0, description="% of claims not supported")
    missing_rate: float = Field(default=0.0, description="% of ground truth claims not covered")


class EvalResult(BaseModel):
    """Complete evaluation result for a single question."""
    question: str
    expected_answer: str
    actual_answer: str
    eval_type: str = "A"
    question_type: str = "其他"
    retrieval: RetrievalMetrics = Field(default_factory=RetrievalMetrics)
    generation: GenerationMetrics = Field(default_factory=GenerationMetrics)
    claims: list[ClaimEvalResult] = Field(default_factory=list)
    retrieved_chunk_ids: list[str] = Field(default_factory=list)
    retrieved_doc_ids: list[str] = Field(default_factory=list)
    timings: dict = Field(default_factory=dict)
    error: str | None = None
