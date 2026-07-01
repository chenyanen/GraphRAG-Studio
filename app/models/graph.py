from pydantic import BaseModel, Field


class EntityType:
    PERSON = "PERSON"
    ORG = "ORG"
    LOCATION = "LOCATION"
    EVENT = "EVENT"
    CONCEPT = "CONCEPT"
    DATE = "DATE"
    PRODUCT = "PRODUCT"
    METRIC = "METRIC"


class GraphEntity(BaseModel):
    name: str
    type: str = EntityType.CONCEPT
    description: str = ""
    frequency: int = 1


class GraphRelation(BaseModel):
    source: str
    target: str
    relation: str
    description: str = ""


class ExtractedEntities(BaseModel):
    entities: list[GraphEntity] = Field(default_factory=list)
    relations: list[GraphRelation] = Field(default_factory=list)


class GraphCommunity(BaseModel):
    id: int
    level: int = 0
    title: str = ""
    summary: str = ""
    entity_count: int = 0
    parent_id: int | None = None


class GraphSearchResult(BaseModel):
    entities: list[dict] = Field(default_factory=list)
    relations: list[dict] = Field(default_factory=list)
    communities: list[dict] = Field(default_factory=list)


class GraphOverview(BaseModel):
    entity_count: int = 0
    relation_count: int = 0
    community_count: int = 0
    top_communities: list[dict] = Field(default_factory=list)


class GraphNeighborResult(BaseModel):
    entity: dict
    neighbors: list[dict] = Field(default_factory=list)
    relations: list[dict] = Field(default_factory=list)
