from uuid import UUID
from pydantic import BaseModel, Field


class SourceRef(BaseModel):
    doc_id: str
    doc_title: str = ""
    page_range: list[int] = Field(default_factory=list)
    heading: list[str] = Field(default_factory=list)
    score: float = 0.0


class RecallResult(BaseModel):
    chunk_id: str
    text: str
    score: float
    doc_id: str
    doc_title: str = ""
    page_range: list[int] = Field(default_factory=list)
    heading_hierarchy: list[str] = Field(default_factory=list)
    source: str = ""


class AssembledContext(BaseModel):
    contexts: list[RecallResult]
    sources: list[SourceRef] = Field(default_factory=list)
    total_tokens: int = 0


class ChatResponse(BaseModel):
    answer: str
    sources: list[SourceRef] = Field(default_factory=list)
    strategy: str = "direct"
    hallucination_score: float | None = None
    timings: dict = Field(default_factory=dict)
    session_id: str | None = None
