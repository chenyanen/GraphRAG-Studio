"""GraphRAG: Entity knowledge graph construction, community detection, and graph-based retrieval."""
from app.graph.kuzu_store import kuzu_store


def get_entity_extractor():
    from app.graph.extractor import entity_extractor
    return entity_extractor


def get_graph_builder():
    from app.graph.builder import graph_builder
    return graph_builder


def get_community_detector():
    from app.graph.community import community_detector
    return community_detector


def get_community_summarizer():
    from app.graph.summarizer import community_summarizer
    return community_summarizer


def get_graph_local_recaller():
    from app.graph.recall import graph_local_recaller
    return graph_local_recaller


def get_graph_global_recaller():
    from app.graph.recall import graph_global_recaller
    return graph_global_recaller
