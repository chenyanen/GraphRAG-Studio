from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    query: str
    session_id: str | None = None
    top_k: int = 3


class QuerySignals(BaseModel):
    original: str
    intent: str = "fuzzy"  # precise / fuzzy / comparison / summary / locating
    rewrites: list[str] = Field(default_factory=list)
    hyde_answer: str | None = None
    entities: list[dict] = Field(default_factory=list)
