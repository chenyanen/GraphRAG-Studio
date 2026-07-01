from datetime import datetime
from enum import Enum
from uuid import UUID, uuid4
from pydantic import BaseModel, Field


class DocumentStatus(str, Enum):
    PENDING = "pending"
    PARSING = "parsing"
    CHUNKING = "chunking"
    INDEXING = "indexing"
    INDEXED = "indexed"
    GRAPH_BUILDING = "graph_building"
    FAILED = "failed"


class ParseMethod(str, Enum):
    STANDARD = "standard"
    PRECISION = "precision"
    MULTIMODAL = "multimodal"


class Document(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    title: str
    file_name: str
    file_type: str
    file_size: int | None = None
    file_path: str
    parse_method: ParseMethod | None = None
    status: DocumentStatus = DocumentStatus.PENDING
    chunk_count: int = 0
    metadata: dict = Field(default_factory=dict)
    content_hash: str | None = None
    created_at: datetime = Field(default_factory=datetime.now)
    updated_at: datetime = Field(default_factory=datetime.now)
    indexed_at: datetime | None = None


class DocumentCreate(BaseModel):
    title: str
    file_name: str
    file_type: str
    file_size: int | None = None
    file_path: str
    parse_method: ParseMethod = ParseMethod.STANDARD


class DocumentUpdate(BaseModel):
    title: str | None = None
    metadata: dict | None = None
