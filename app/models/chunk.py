from datetime import datetime
from uuid import UUID, uuid4
from pydantic import BaseModel, Field


class ImageRef(BaseModel):
    path: str
    description: str = ""
    page: int | None = None


class ParsedBlock(BaseModel):
    doc_id: str
    block_type: str  # title / text / table / figure / formula
    content: str
    page: int | None = None
    position: dict | None = None
    images: list[ImageRef] = Field(default_factory=list)
    table_data: list | None = None
    parse_method: str = "standard"
    confidence: float | None = None
    metadata: dict = Field(default_factory=dict)


class Chunk(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    doc_id: UUID
    chunk_index: int
    text: str
    summary: str | None = None
    keywords: list[str] = Field(default_factory=list)
    heading_hierarchy: list[str] = Field(default_factory=list)
    page_range: list[int] = Field(default_factory=list)
    block_types: list[str] = Field(default_factory=list)
    token_count: int = 0
    split_strategy: str = "fixed_token"
    parent_id: UUID | None = None
    content_hash: str | None = None
    position: dict | None = None
    images: list[ImageRef] = Field(default_factory=list)
    metadata: dict = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=datetime.now)


class ChunkCreate(BaseModel):
    doc_id: UUID
    chunk_index: int
    text: str
    token_count: int
    split_strategy: str = "fixed_token"
    heading_hierarchy: list[str] = Field(default_factory=list)
    page_range: list[int] = Field(default_factory=list)
    block_types: list[str] = Field(default_factory=list)
    metadata: dict = Field(default_factory=dict)
