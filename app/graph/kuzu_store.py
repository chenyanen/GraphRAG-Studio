"""Kuzu graph database store for entity knowledge graph.

Uses asyncio.to_thread() + threading.Lock to ensure thread safety
with Kuzu's non-thread-safe Connection in an async FastAPI context.
"""
import asyncio
import threading
import logging
import kuzu
from app.config import settings

logger = logging.getLogger(__name__)

SCHEMA_DDL = [
    # Node tables
    """
    CREATE NODE TABLE IF NOT EXISTS Entity (
        name_kb_id STRING,
        name STRING,
        kb_id STRING,
        type STRING,
        description STRING,
        frequency INT64,
        PRIMARY KEY (name_kb_id)
    )
    """,
    """
    CREATE NODE TABLE IF NOT EXISTS ChunkNode (
        id STRING,
        doc_id STRING,
        kb_id STRING,
        text_preview STRING,
        PRIMARY KEY (id)
    )
    """,
    """
    CREATE NODE TABLE IF NOT EXISTS DocumentNode (
        id STRING,
        kb_id STRING,
        title STRING,
        PRIMARY KEY (id)
    )
    """,
    """
    CREATE NODE TABLE IF NOT EXISTS Community (
        id INT64,
        kb_id STRING,
        level INT64,
        title STRING,
        summary STRING,
        generated BOOL,
        PRIMARY KEY (id)
    )
    """,
    # Relationship tables
    """
    CREATE REL TABLE IF NOT EXISTS MENTIONS (
        FROM ChunkNode TO Entity,
        count INT64,
        weight DOUBLE
    )
    """,
    """
    CREATE REL TABLE IF NOT EXISTS RELATED_TO (
        FROM Entity TO Entity,
        relation STRING,
        description STRING
    )
    """,
    """
    CREATE REL TABLE IF NOT EXISTS BELONGS_TO_DOC (
        FROM Entity TO DocumentNode,
        frequency INT64
    )
    """,
    """
    CREATE REL TABLE IF NOT EXISTS BELONGS_TO (
        FROM Entity TO Community
    )
    """,
    """
    CREATE REL TABLE IF NOT EXISTS PARENT_OF (
        FROM Community TO Community,
        level INT64
    )
    """,
]


def _entity_key(name: str, kb_id: str) -> str:
    """Build synthetic primary key for Entity: name|kb_id."""
    return f"{name}|{kb_id}"


def _esc(s: str) -> str:
    """Escape single quotes for Cypher string literals."""
    return s.replace("'", "\\'")


class KuzuStore:
    """Manages Kuzu graph database for entity knowledge graph."""

    def __init__(self):
        self._db: kuzu.Database | None = None
        self._lock = threading.Lock()

    # ── Lifecycle ──────────────────────────────────────────────

    def connect(self):
        self._db = kuzu.Database(str(settings.kuzu_db_path))

    def disconnect(self):
        self._db = None

    async def ensure_schema(self):
        """Create tables if they don't exist (idempotent)."""
        for ddl in SCHEMA_DDL:
            await self._execute_async(ddl.strip())
        logger.info("Kuzu schema ensured")

    async def migrate_schema(self):
        """Drop all tables and recreate with new schema (destroys all data)."""
        for table in ["MENTIONS", "RELATED_TO", "BELONGS_TO", "BELONGS_TO_DOC", "PARENT_OF"]:
            await self._execute_async(f"DROP TABLE IF EXISTS {table}")
        for table in ["Entity", "ChunkNode", "DocumentNode", "Community"]:
            await self._execute_async(f"DROP TABLE IF EXISTS {table}")
        for ddl in SCHEMA_DDL:
            await self._execute_async(ddl.strip())
        logger.info("Kuzu schema migrated (all data dropped)")

    # ── Core execution ─────────────────────────────────────────

    def _execute_sync(self, query: str) -> list[list]:
        """Execute a Cypher query synchronously. Called via to_thread."""
        conn = kuzu.Connection(self._db)
        try:
            result = conn.execute(query)
            rows = []
            while result.has_next():
                rows.append(result.get_next())
            return rows
        finally:
            pass

    async def _execute_async(self, query: str) -> list[list]:
        """Execute a query in a thread to avoid blocking async loop."""
        return await asyncio.to_thread(self._execute_sync, query)

    def _execute_batch_sync(self, queries: list[str]) -> None:
        """Execute multiple Cypher queries in a single Kuzu Connection."""
        conn = kuzu.Connection(self._db)
        try:
            for q in queries:
                conn.execute(q)
        finally:
            pass

    async def _execute_batch(self, queries: list[str]) -> None:
        """Batch execute queries in one thread dispatch."""
        if not queries:
            return
        await asyncio.to_thread(self._execute_batch_sync, queries)

    def _execute_sync_with_columns(self, query: str) -> list[dict]:
        """Execute and return rows as dicts keyed by column names."""
        conn = kuzu.Connection(self._db)
        try:
            result = conn.execute(query)
            cols = result.get_column_names()
            rows = []
            while result.has_next():
                row = result.get_next()
                rows.append(dict(zip(cols, row)))
            return rows
        finally:
            pass

    async def _execute_with_columns(self, query: str) -> list[dict]:
        return await asyncio.to_thread(self._execute_sync_with_columns, query)

    # ── Entity CRUD ────────────────────────────────────────────

    async def upsert_entity(self, name: str, type_: str, description: str, kb_id: str) -> None:
        """Insert or merge an entity node."""
        ek = _entity_key(name, kb_id)
        query = (
            f"MERGE (e:Entity {{name_kb_id: '{_esc(ek)}'}}) "
            f"ON CREATE SET e.name = '{_esc(name)}', e.kb_id = '{_esc(kb_id)}', "
            f"e.type = '{_esc(type_)}', e.description = '{_esc(description)}', e.frequency = 1 "
            f"ON MATCH SET e.frequency = e.frequency + 1"
        )
        await self._execute_async(query)

    async def upsert_entities_batch(self, entities: list[dict], kb_id: str) -> None:
        """Batch upsert entities in a single thread dispatch."""
        queries = []
        for e in entities:
            ek = _entity_key(e["name"], kb_id)
            queries.append(
                f"MERGE (e:Entity {{name_kb_id: '{_esc(ek)}'}}) "
                f"ON CREATE SET e.name = '{_esc(e['name'])}', e.kb_id = '{_esc(kb_id)}', "
                f"e.type = '{_esc(e['type'])}', e.description = '{_esc(e['description'])}', e.frequency = 1 "
                f"ON MATCH SET e.frequency = e.frequency + 1"
            )
        await self._execute_batch(queries)

    async def upsert_relation(self, source: str, target: str, relation: str, description: str, kb_id: str) -> None:
        """Insert a relationship between two entities."""
        sk = _entity_key(source, kb_id)
        tk = _entity_key(target, kb_id)
        query = (
            f"MATCH (a:Entity {{name_kb_id: '{_esc(sk)}'}}), (b:Entity {{name_kb_id: '{_esc(tk)}'}}) "
            f"MERGE (a)-[rel:RELATED_TO {{relation: '{_esc(relation)}', description: '{_esc(description)}'}}]->(b)"
        )
        await self._execute_async(query)

    async def upsert_relations_batch(self, relations: list[dict], kb_id: str) -> None:
        """Batch upsert relations in a single thread dispatch."""
        queries = []
        for r in relations:
            sk = _entity_key(r["source"], kb_id)
            tk = _entity_key(r["target"], kb_id)
            queries.append(
                f"MATCH (a:Entity {{name_kb_id: '{_esc(sk)}'}}), (b:Entity {{name_kb_id: '{_esc(tk)}'}}) "
                f"MERGE (a)-[r:RELATED_TO {{relation: '{_esc(r['relation'])}', description: '{_esc(r['description'])}'}}]->(b)"
            )
        await self._execute_batch(queries)

    # ── Chunk-Entity linking ───────────────────────────────────

    async def upsert_chunk_node(self, chunk_id: str, doc_id: str, text_preview: str, kb_id: str) -> None:
        """Insert or update a ChunkNode."""
        tp = text_preview[:200]
        query = (
            f"MERGE (c:ChunkNode {{id: '{_esc(chunk_id)}'}}) "
            f"ON CREATE SET c.doc_id = '{_esc(doc_id)}', c.kb_id = '{_esc(kb_id)}', c.text_preview = '{_esc(tp)}' "
            f"ON MATCH SET c.text_preview = '{_esc(tp)}'"
        )
        await self._execute_async(query)

    async def link_chunk_entity(self, chunk_id: str, entity_name: str, kb_id: str, weight: float = 1.0) -> None:
        """Link a chunk to an entity via MENTIONS."""
        ek = _entity_key(entity_name, kb_id)
        query = (
            f"MATCH (c:ChunkNode {{id: '{_esc(chunk_id)}'}}), (e:Entity {{name_kb_id: '{_esc(ek)}'}}) "
            f"MERGE (c)-[m:MENTIONS]->(e) "
            f"ON CREATE SET m.count = 1, m.weight = {weight} "
            f"ON MATCH SET m.count = m.count + 1, m.weight = m.weight + {weight}"
        )
        await self._execute_async(query)

    async def link_chunk_entities_batch(self, links: list[dict], kb_id: str) -> None:
        """Batch link chunks to entities in a single thread dispatch."""
        queries = []
        for link in links:
            ek = _entity_key(link["entity_name"], kb_id)
            w = link.get("weight", 1.0)
            queries.append(
                f"MATCH (c:ChunkNode {{id: '{_esc(link['chunk_id'])}'}}), (e:Entity {{name_kb_id: '{_esc(ek)}'}}) "
                f"MERGE (c)-[m:MENTIONS]->(e) "
                f"ON CREATE SET m.count = 1, m.weight = {w} "
                f"ON MATCH SET m.count = m.count + 1, m.weight = m.weight + {w}"
            )
        await self._execute_batch(queries)

    # ── Document node operations ──────────────────────────────

    async def upsert_document_node(self, doc_id: str, title: str, kb_id: str) -> None:
        """Create or update a DocumentNode."""
        t = title[:100]
        query = (
            f"MERGE (d:DocumentNode {{id: '{_esc(doc_id)}'}}) "
            f"ON CREATE SET d.kb_id = '{_esc(kb_id)}', d.title = '{_esc(t)}' "
            f"ON MATCH SET d.title = '{_esc(t)}'"
        )
        await self._execute_async(query)

    async def link_entity_to_document(self, entity_name: str, doc_id: str, kb_id: str, frequency: int = 1) -> None:
        """Link an entity to its document via BELONGS_TO_DOC."""
        ek = _entity_key(entity_name, kb_id)
        query = (
            f"MATCH (e:Entity {{name_kb_id: '{_esc(ek)}'}}), (d:DocumentNode {{id: '{_esc(doc_id)}'}}) "
            f"MERGE (e)-[b:BELONGS_TO_DOC]->(d) "
            f"ON CREATE SET b.frequency = {frequency} "
            f"ON MATCH SET b.frequency = b.frequency + {frequency}"
        )
        await self._execute_async(query)

    async def get_doc_ids_for_entity(self, entity_name: str, kb_id: str) -> list[dict]:
        """Get document IDs that an entity belongs to."""
        ek = _entity_key(entity_name, kb_id)
        rows = await self._execute_with_columns(
            f"MATCH (e:Entity {{name_kb_id: '{_esc(ek)}'}})-[:BELONGS_TO_DOC]->(d:DocumentNode) "
            f"RETURN d.id AS doc_id, d.title AS title"
        )
        return rows

    async def get_entities_with_docs(self, entity_names: list[str], kb_id: str) -> list[dict]:
        """Get entities with their document IDs appended."""
        if not entity_names:
            return []
        keys = [_entity_key(n, kb_id) for n in entity_names]
        escaped = ", ".join(f"'{_esc(k)}'" for k in keys)
        rows = await self._execute_with_columns(
            f"MATCH (e:Entity)-[:BELONGS_TO_DOC]->(d:DocumentNode) "
            f"WHERE e.name_kb_id IN [{escaped}] "
            f"RETURN e.name AS name, e.type AS type, e.description AS description, "
            f"e.frequency AS frequency, d.id AS doc_id, d.title AS doc_title"
        )
        result = {}
        for row in rows:
            name = row["name"]
            if name not in result:
                result[name] = {
                    "name": name,
                    "type": row.get("type", ""),
                    "description": row.get("description", ""),
                    "frequency": row.get("frequency", 0),
                    "doc_ids": [],
                    "doc_titles": [],
                }
            result[name]["doc_ids"].append(row.get("doc_id", ""))
            result[name]["doc_titles"].append(row.get("doc_title", ""))
        return list(result.values())

    # ── Community operations ───────────────────────────────────

    async def write_communities(self, communities: list[dict], kb_id: str) -> None:
        """Write community nodes and BELONGS_TO + PARENT_OF relations (batch)."""
        queries = []
        for comm in communities:
            cid = comm["id"]
            level = comm.get("level", 0)
            title = comm.get("title", "")
            summary = comm.get("summary", "")
            generated = comm.get("generated", False)
            parent_id = comm.get("parent_id")

            queries.append(
                f"MERGE (c:Community {{id: {cid}}}) "
                f"ON CREATE SET c.kb_id = '{_esc(kb_id)}', c.level = {level}, c.title = '{_esc(title)}', "
                f"c.summary = '{_esc(summary)}', c.generated = {str(generated).lower()} "
                f"ON MATCH SET c.title = '{_esc(title)}', c.summary = '{_esc(summary)}', c.generated = {str(generated).lower()}"
            )

            for entity_name in comm.get("entity_names", []):
                ek = _entity_key(entity_name, kb_id)
                queries.append(
                    f"MATCH (e:Entity {{name_kb_id: '{_esc(ek)}'}}), (c:Community {{id: {cid}}}) "
                    f"MERGE (e)-[:BELONGS_TO]->(c)"
                )

            if parent_id is not None:
                queries.append(
                    f"MATCH (p:Community {{id: {parent_id}}}), (c:Community {{id: {cid}}}) "
                    f"MERGE (p)-[:PARENT_OF {{level: {level}}}]->(c)"
                )
        await self._execute_batch(queries)

    # ── Queries ────────────────────────────────────────────────

    async def search_entities(self, keyword: str, kb_id: str, limit: int = 20) -> list[dict]:
        """Search entities by keyword (case-insensitive name contains)."""
        kw = _esc(keyword).lower()
        query = (
            f"MATCH (e:Entity) WHERE e.kb_id = '{_esc(kb_id)}' AND lower(e.name) CONTAINS '{kw}' "
            f"RETURN e.name AS name, e.type AS type, e.description AS description, "
            f"e.frequency AS frequency ORDER BY e.frequency DESC LIMIT {limit}"
        )
        return await self._execute_with_columns(query)

    async def get_neighbors(self, entity_name: str, kb_id: str, hops: int = 1) -> dict:
        """Get ego-network for an entity: neighbors and relations."""
        ek = _entity_key(entity_name, kb_id)
        entity_rows = await self._execute_with_columns(
            f"MATCH (e:Entity {{name_kb_id: '{_esc(ek)}'}}) "
            f"RETURN e.name AS name, e.type AS type, e.description AS description, e.frequency AS frequency"
        )
        if not entity_rows:
            return {"entity": None, "neighbors": [], "relations": []}

        out_query = (
            f"MATCH (e:Entity {{name_kb_id: '{_esc(ek)}'}})-[r:RELATED_TO]->(n:Entity) "
            f"RETURN 'out' AS direction, e.name AS source, n.name AS neighbor, n.type AS neighbor_type, "
            f"n.description AS neighbor_desc, r.relation AS relation, r.description AS description "
            f"LIMIT 100"
        )
        in_query = (
            f"MATCH (n:Entity)-[r:RELATED_TO]->(e:Entity {{name_kb_id: '{_esc(ek)}'}}) "
            f"RETURN 'in' AS direction, n.name AS source, n.name AS neighbor, n.type AS neighbor_type, "
            f"n.description AS neighbor_desc, r.relation AS relation, r.description AS description "
            f"LIMIT 100"
        )
        out_rows = await self._execute_with_columns(out_query)
        in_rows = await self._execute_with_columns(in_query)
        rows = out_rows + in_rows

        neighbors = {}
        relations = []
        for row in rows:
            nn = row.get("neighbor")
            if nn not in neighbors:
                neighbors[nn] = {
                    "name": nn,
                    "type": row.get("neighbor_type", ""),
                    "description": row.get("neighbor_desc", ""),
                }
            direction = row.get("direction", "out")
            if direction == "out":
                rel_source = row.get("source", "")
                rel_target = nn
            else:
                rel_source = nn
                rel_target = entity_name
            relations.append({
                "source": rel_source,
                "target": rel_target,
                "relation": row.get("relation", ""),
                "description": row.get("description", ""),
            })

        return {
            "entity": entity_rows[0],
            "neighbors": list(neighbors.values()),
            "relations": relations,
        }

    async def get_chunks_for_entity(self, entity_name: str, kb_id: str) -> list[dict]:
        """Get all chunks that mention an entity."""
        ek = _entity_key(entity_name, kb_id)
        query = (
            f"MATCH (c:ChunkNode)-[m:MENTIONS]->(e:Entity {{name_kb_id: '{_esc(ek)}'}}) "
            f"RETURN c.id AS chunk_id, c.doc_id AS doc_id, c.text_preview AS text_preview, "
            f"m.count AS mention_count, m.weight AS weight "
            f"ORDER BY m.weight DESC LIMIT 50"
        )
        return await self._execute_with_columns(query)

    async def get_chunks_for_entities(self, entity_names: list[str], kb_id: str, limit: int = 50) -> list[dict]:
        """Get chunks mentioning any of the given entities."""
        if not entity_names:
            return []
        keys = [_entity_key(n, kb_id) for n in entity_names]
        escaped = ", ".join(f"'{_esc(k)}'" for k in keys)
        query = (
            f"MATCH (c:ChunkNode)-[m:MENTIONS]->(e:Entity) "
            f"WHERE e.name_kb_id IN [{escaped}] "
            f"RETURN c.id AS chunk_id, c.doc_id AS doc_id, c.text_preview AS text_preview, "
            f"e.name AS entity_name, m.weight AS weight "
            f"ORDER BY m.weight DESC LIMIT {limit}"
        )
        return await self._execute_with_columns(query)

    async def get_entities_for_doc(self, doc_id: str, kb_id: str) -> list[dict]:
        """Get all entities referenced by chunks of a document."""
        query = (
            f"MATCH (c:ChunkNode {{doc_id: '{_esc(doc_id)}'}})-[:MENTIONS]->(e:Entity) "
            f"WHERE c.kb_id = '{_esc(kb_id)}' "
            f"RETURN e.name AS name, e.type AS type, e.description AS description, "
            f"e.frequency AS frequency ORDER BY e.frequency DESC"
        )
        rows = await self._execute_with_columns(query)
        seen = set()
        deduped = []
        for row in rows:
            name = row.get("name")
            if name and name not in seen:
                seen.add(name)
                deduped.append(row)
        return deduped

    async def get_entities_for_chunk(self, chunk_id: str) -> list[dict]:
        """Get entities mentioned in a specific chunk."""
        query = (
            f"MATCH (c:ChunkNode {{id: '{_esc(chunk_id)}'}})-[m:MENTIONS]->(e:Entity) "
            f"RETURN e.name AS name, e.type AS type, e.description AS description, m.weight AS weight"
        )
        return await self._execute_with_columns(query)

    # ── Graph exploration (initial view) ───────────────────────

    async def get_top_entities(self, kb_id: str, limit: int = 50) -> list[dict]:
        """Get top entities by frequency for initial graph view."""
        return await self._execute_with_columns(
            f"MATCH (e:Entity) WHERE e.kb_id = '{_esc(kb_id)}' "
            f"RETURN e.name AS name, e.type AS type, "
            f"e.description AS description, e.frequency AS frequency "
            f"ORDER BY e.frequency DESC LIMIT {limit}"
        )

    async def get_top_relations(self, entity_names: list[str], kb_id: str, limit: int = 100) -> list[dict]:
        """Get relations among top entities."""
        if not entity_names:
            return []
        keys = [_entity_key(n, kb_id) for n in entity_names]
        escaped = ", ".join(f"'{_esc(k)}'" for k in keys)
        return await self._execute_with_columns(
            f"MATCH (a:Entity)-[r:RELATED_TO]->(b:Entity) "
            f"WHERE a.name_kb_id IN [{escaped}] AND b.name_kb_id IN [{escaped}] "
            f"RETURN a.name AS source, b.name AS target, r.relation AS relation, "
            f"r.description AS description LIMIT {limit}"
        )

    # ── Graph export (for community detection) ─────────────────

    async def export_graph(self, kb_id: str) -> tuple[list[dict], list[dict]]:
        """Export entities and relations for a specific KB for community detection."""
        entities = await self._execute_with_columns(
            f"MATCH (e:Entity) WHERE e.kb_id = '{_esc(kb_id)}' "
            f"RETURN e.name AS name, e.type AS type, e.description AS description"
        )
        relations = await self._execute_with_columns(
            f"MATCH (a:Entity)-[r:RELATED_TO]->(b:Entity) "
            f"WHERE a.kb_id = '{_esc(kb_id)}' AND b.kb_id = '{_esc(kb_id)}' "
            f"RETURN a.name AS source, b.name AS target, r.relation AS relation, r.description AS description"
        )
        return entities, relations

    async def get_all_communities(self, kb_id: str) -> list[dict]:
        """Get all communities for a KB."""
        return await self._execute_with_columns(
            f"MATCH (c:Community) WHERE c.kb_id = '{_esc(kb_id)}' "
            f"RETURN c.id AS id, c.level AS level, "
            f"c.title AS title, c.summary AS summary, c.generated AS generated "
            f"ORDER BY c.level, c.id"
        )

    async def get_community_detail(self, community_id: int, kb_id: str) -> dict | None:
        """Get community detail with member entities."""
        comm_rows = await self._execute_with_columns(
            f"MATCH (c:Community {{id: {community_id}}}) WHERE c.kb_id = '{_esc(kb_id)}' "
            f"RETURN c.id AS id, c.level AS level, c.title AS title, c.summary AS summary"
        )
        if not comm_rows:
            return None

        entity_rows = await self._execute_with_columns(
            f"MATCH (e:Entity)-[:BELONGS_TO]->(c:Community {{id: {community_id}}}) "
            f"WHERE e.kb_id = '{_esc(kb_id)}' "
            f"RETURN e.name AS name, e.type AS type, e.description AS description"
        )

        child_rows = await self._execute_with_columns(
            f"MATCH (c:Community {{id: {community_id}}})-[:PARENT_OF]->(child:Community) "
            f"RETURN child.id AS id, child.level AS level, child.title AS title"
        )

        result = comm_rows[0]
        result["entities"] = entity_rows
        result["children"] = child_rows
        return result

    # ── Statistics ─────────────────────────────────────────────

    async def get_overview(self, kb_id: str) -> dict:
        """Get high-level graph statistics for a KB."""
        entity_count = await self._execute_with_columns(
            f"MATCH (e:Entity) WHERE e.kb_id = '{_esc(kb_id)}' RETURN count(e) AS cnt"
        )
        relation_count = await self._execute_with_columns(
            f"MATCH (a:Entity)-[r:RELATED_TO]->(b:Entity) "
            f"WHERE a.kb_id = '{_esc(kb_id)}' AND b.kb_id = '{_esc(kb_id)}' "
            f"RETURN count(r) AS cnt"
        )
        community_count = await self._execute_with_columns(
            f"MATCH (c:Community) WHERE c.kb_id = '{_esc(kb_id)}' RETURN count(c) AS cnt"
        )
        top_comms = await self._execute_with_columns(
            f"MATCH (e:Entity)-[:BELONGS_TO]->(c:Community) "
            f"WHERE e.kb_id = '{_esc(kb_id)}' AND c.kb_id = '{_esc(kb_id)}' "
            f"RETURN c.id AS id, c.level AS level, c.title AS title, count(e) AS entity_count "
            f"ORDER BY entity_count DESC LIMIT 10"
        )

        return {
            "entity_count": entity_count[0]["cnt"] if entity_count else 0,
            "relation_count": relation_count[0]["cnt"] if relation_count else 0,
            "community_count": community_count[0]["cnt"] if community_count else 0,
            "top_communities": top_comms,
        }

    # ── Cleanup ────────────────────────────────────────────────

    async def delete_doc_entities(self, doc_id: str, kb_id: str) -> None:
        """Delete all graph elements for a document, including orphaned entities."""
        # 1. Gather entity names linked to this document's chunks
        chunk_entity_rows = await self._execute_async(
            f"MATCH (c:ChunkNode {{doc_id: '{_esc(doc_id)}'}})-[:MENTIONS]->(e:Entity) "
            f"WHERE c.kb_id = '{_esc(kb_id)}' "
            f"RETURN e.name"
        )
        chunk_linked = [row[0] for row in (chunk_entity_rows or [])]

        # 2. Gather entity names linked via BELONGS_TO_DOC
        doc_entity_rows = await self._execute_async(
            f"MATCH (e:Entity)-[:BELONGS_TO_DOC]->(d:DocumentNode {{id: '{_esc(doc_id)}'}}) "
            f"WHERE d.kb_id = '{_esc(kb_id)}' "
            f"RETURN e.name"
        )
        doc_linked = [row[0] for row in (doc_entity_rows or [])]

        all_linked = set(chunk_linked + doc_linked)

        # 3. Delete ChunkNodes (MENTIONS cascade)
        await self._execute_async(
            f"MATCH (c:ChunkNode {{doc_id: '{_esc(doc_id)}'}}) WHERE c.kb_id = '{_esc(kb_id)}' DETACH DELETE c"
        )
        # 4. Delete DocumentNode (BELONGS_TO_DOC cascade)
        await self._execute_async(
            f"MATCH (d:DocumentNode {{id: '{_esc(doc_id)}'}}) WHERE d.kb_id = '{_esc(kb_id)}' DETACH DELETE d"
        )

        # 5. Remove orphaned entities (no remaining doc associations within this KB)
        for name in all_linked:
            ek = _entity_key(name, kb_id)
            remaining = await self._execute_async(
                f"MATCH (e:Entity {{name_kb_id: '{_esc(ek)}'}})-[:BELONGS_TO_DOC]->(d:DocumentNode) "
                "RETURN count(d) AS cnt"
            )
            cnt = remaining[0][0] if remaining else 0
            if cnt == 0:
                mentions = await self._execute_async(
                    f"MATCH (c:ChunkNode)-[:MENTIONS]->(e:Entity {{name_kb_id: '{_esc(ek)}'}}) "
                    "RETURN count(c) AS cnt"
                )
                mcnt = mentions[0][0] if mentions else 0
                if mcnt == 0:
                    await self._execute_async(
                        f"MATCH (e:Entity {{name_kb_id: '{_esc(ek)}'}}) DETACH DELETE e"
                    )
                    try:
                        from app.storage.qdrant_store import qdrant_store as qs
                        qs.delete_entity(name)
                    except Exception:
                        pass
        logger.info(f"Deleted graph nodes for doc: {doc_id} (kb: {kb_id})")

    async def cleanup_orphaned_entities(self, kb_id: str, force: bool = False) -> int:
        """Delete entities with no BELONGS_TO_DOC or MENTIONS edges for a KB.
        If force=True, delete all data for the KB."""
        if force:
            await self._execute_async(f"MATCH (c:ChunkNode) WHERE c.kb_id = '{_esc(kb_id)}' DETACH DELETE c")
            await self._execute_async(f"MATCH (d:DocumentNode) WHERE d.kb_id = '{_esc(kb_id)}' DETACH DELETE d")
            await self._execute_async(f"MATCH (e:Entity) WHERE e.kb_id = '{_esc(kb_id)}' DETACH DELETE e")
            await self._execute_async(f"MATCH (c:Community) WHERE c.kb_id = '{_esc(kb_id)}' DETACH DELETE c")
            logger.info(f"Force-cleaned all graph data for kb: {kb_id}")
            return -1

        # Check for orphaned ChunkNodes
        chunk_rows = await self._execute_async(
            f"MATCH (c:ChunkNode) WHERE c.kb_id = '{_esc(kb_id)}' RETURN c.doc_id"
        )
        seen_doc_ids = set()
        for row in (chunk_rows or []):
            did = str(row[0])
            if did in seen_doc_ids:
                continue
            seen_doc_ids.add(did)
            doc_exists = await self._execute_async(
                f"MATCH (d:DocumentNode {{id: '{_esc(did)}'}}) WHERE d.kb_id = '{_esc(kb_id)}' RETURN count(d)"
            )
            if not doc_exists or doc_exists[0][0] == 0:
                await self._execute_async(
                    f"MATCH (c:ChunkNode {{doc_id: '{_esc(did)}'}}) WHERE c.kb_id = '{_esc(kb_id)}' DETACH DELETE c"
                )

        # Get all entity names for this KB
        rows = await self._execute_async(
            f"MATCH (e:Entity) WHERE e.kb_id = '{_esc(kb_id)}' RETURN e.name, e.name_kb_id"
        )
        all_entities = [(row[0], row[1]) for row in (rows or [])]

        orphan_names = []
        for name, name_kb_id in all_entities:
            doc_rows = await self._execute_async(
                f"MATCH (e:Entity {{name_kb_id: '{_esc(name_kb_id)}'}})-[:BELONGS_TO_DOC]->(d) RETURN count(d)"
            )
            doc_cnt = doc_rows[0][0] if doc_rows else 0
            mention_rows = await self._execute_async(
                f"MATCH (c:ChunkNode)-[:MENTIONS]->(e:Entity {{name_kb_id: '{_esc(name_kb_id)}'}}) RETURN count(c)"
            )
            mention_cnt = mention_rows[0][0] if mention_rows else 0
            if doc_cnt == 0 and mention_cnt == 0:
                orphan_names.append((name, name_kb_id))

        for name, name_kb_id in orphan_names:
            await self._execute_async(
                f"MATCH (e:Entity {{name_kb_id: '{_esc(name_kb_id)}'}}) DETACH DELETE e"
            )
            try:
                from app.storage.qdrant_store import qdrant_store as qs
                qs.delete_entity(name)
            except Exception:
                pass
        logger.info(f"Cleaned up {len(orphan_names)} orphaned entities for kb: {kb_id}")
        return len(orphan_names)

    async def delete_all(self) -> None:
        """Drop all data (for testing)."""
        await self.migrate_schema()


kuzu_store = KuzuStore()
