"""Leiden community detection on entity knowledge graph.

Uses python-igraph + leidenalg for hierarchical community detection.
"""
import logging
import igraph as ig
import leidenalg
from app.config import settings

logger = logging.getLogger(__name__)


class CommunityDetector:
    """Detect communities in the entity knowledge graph using Leiden algorithm."""

    def detect(self, graph_data: tuple[list[dict], list[dict]]) -> list[dict]:
        """Detect hierarchical communities from graph export.

        Args:
            graph_data: (entities, relations) from kuzu_store.export_graph()

        Returns:
            List of community dicts: {id, level, entity_names, parent_id}
        """
        entities, relations = graph_data
        if len(entities) < settings.graph_community_min_size:
            logger.info(f"Too few entities ({len(entities)}) for community detection")
            return []

        # Build igraph
        g, entity_names = self._build_igraph(entities, relations)
        if g.vcount() < settings.graph_community_min_size:
            return []

        # Run hierarchical Leiden
        communities = self._leiden_hierarchical(
            g, entity_names,
            level=0,
            max_levels=settings.graph_community_max_levels,
            min_size=settings.graph_community_min_size,
        )

        logger.info(f"CommunityDetector: found {len(communities)} communities across levels")
        return communities

    def _build_igraph(self, entities: list[dict], relations: list[dict]) -> tuple[ig.Graph, list[str]]:
        """Build an igraph Graph from entities and relations."""
        name_to_idx = {e["name"]: i for i, e in enumerate(entities)}
        entity_names = [e["name"] for e in entities]

        edges = []
        edge_weights = []
        for rel in relations:
            src = name_to_idx.get(rel["source"])
            tgt = name_to_idx.get(rel["target"])
            if src is not None and tgt is not None and src != tgt:
                edges.append((src, tgt))
                edge_weights.append(1.0)

        g = ig.Graph(n=len(entities), edges=edges, directed=False)
        if edge_weights:
            g.es["weight"] = edge_weights

        return g, entity_names

    def _leiden_hierarchical(
        self,
        g: ig.Graph,
        entity_names: list[str],
        level: int = 0,
        max_levels: int = 3,
        min_size: int = 5,
    ) -> list[dict]:
        """Recursively detect communities hierarchically."""
        if g.vcount() < min_size:
            return []

        try:
            partition = leidenalg.find_partition(
                g,
                leidenalg.ModularityVertexPartition,
                weights="weight" if "weight" in g.edge_attributes() else None,
            )
        except Exception as e:
            logger.warning(f"Leiden algorithm failed at level {level}: {e}")
            return []

        communities = []
        comm_id_counter = [level * 100000]

        for cluster in partition:
            member_indices = list(cluster)
            if len(member_indices) < min_size:
                continue

            comm_id = comm_id_counter[0]
            comm_id_counter[0] += 1

            member_names = [entity_names[i] for i in member_indices]
            communities.append({
                "id": comm_id,
                "level": level,
                "entity_names": member_names,
                "parent_id": None,
                "title": "",
                "summary": "",
                "generated": False,
            })

            # Recurse into sub-communities
            if level + 1 < max_levels and len(member_indices) >= min_size * 2:
                sub_g = g.subgraph(member_indices)
                sub_names = member_names
                sub_comms = self._leiden_hierarchical(
                    sub_g, sub_names, level=level + 1,
                    max_levels=max_levels, min_size=min_size,
                )
                for sc in sub_comms:
                    sc["parent_id"] = comm_id
                communities.extend(sub_comms)

        # Build parent-child adjacency: find which level-N communities nest inside level-(N-1)
        for comm in communities:
            if comm["parent_id"] is not None:
                continue
            if comm["level"] == 0:
                continue
            # Find the parent community at previous level that contains the most overlap
            for parent_comm in communities:
                if parent_comm["level"] != comm["level"] - 1:
                    continue
                overlap = len(set(comm["entity_names"]) & set(parent_comm["entity_names"]))
                if overlap > len(comm["entity_names"]) * 0.5:
                    comm["parent_id"] = parent_comm["id"]
                    break

        return communities


community_detector = CommunityDetector()
