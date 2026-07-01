-- RAG System Database Schema

CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- Documents table
CREATE TABLE IF NOT EXISTS documents (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    title           TEXT NOT NULL,
    file_name       TEXT NOT NULL,
    file_type       VARCHAR(20) NOT NULL,
    file_size       BIGINT,
    file_path       TEXT NOT NULL,
    parse_method    VARCHAR(20),
    status          VARCHAR(20) DEFAULT 'pending',
    chunk_count     INTEGER DEFAULT 0,
    metadata        JSONB DEFAULT '{}',
    content_hash    VARCHAR(64),
    created_at      TIMESTAMPTZ DEFAULT NOW(),
    updated_at      TIMESTAMPTZ DEFAULT NOW(),
    indexed_at      TIMESTAMPTZ
);

-- Chunks table
CREATE TABLE IF NOT EXISTS chunks (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    doc_id          UUID REFERENCES documents(id) ON DELETE CASCADE,
    chunk_index     INTEGER NOT NULL,
    text            TEXT NOT NULL,
    summary         TEXT,
    keywords        TEXT[],
    heading_hierarchy TEXT[],
    page_range      INT[],
    block_types     TEXT[],
    token_count     INTEGER,
    split_strategy  VARCHAR(20),
    parent_id       UUID REFERENCES chunks(id),
    content_hash    VARCHAR(64),
    position        JSONB,
    metadata        JSONB DEFAULT '{}',
    created_at      TIMESTAMPTZ DEFAULT NOW()
);

-- Chunk relations table
CREATE TABLE IF NOT EXISTS chunk_relations (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    source_id       UUID REFERENCES chunks(id) ON DELETE CASCADE,
    target_id       UUID REFERENCES chunks(id) ON DELETE CASCADE,
    relation_type   VARCHAR(20) NOT NULL,
    metadata        JSONB DEFAULT '{}',
    UNIQUE(source_id, target_id, relation_type)
);

-- Images table
CREATE TABLE IF NOT EXISTS images (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    doc_id          UUID REFERENCES documents(id) ON DELETE CASCADE,
    chunk_id        UUID REFERENCES chunks(id) ON DELETE SET NULL,
    file_path       TEXT NOT NULL,
    description     TEXT,
    page            INTEGER,
    position        JSONB,
    image_type      VARCHAR(20),
    created_at      TIMESTAMPTZ DEFAULT NOW()
);

-- Parse tasks table
CREATE TABLE IF NOT EXISTS parse_tasks (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    doc_id          UUID REFERENCES documents(id) ON DELETE CASCADE,
    status          VARCHAR(20) DEFAULT 'pending',
    parse_method    VARCHAR(20),
    progress        SMALLINT DEFAULT 0,
    error_message   TEXT,
    started_at      TIMESTAMPTZ,
    finished_at     TIMESTAMPTZ,
    created_at      TIMESTAMPTZ DEFAULT NOW()
);

-- Indexes
CREATE INDEX IF NOT EXISTS idx_chunks_doc_id ON chunks(doc_id);
CREATE INDEX IF NOT EXISTS idx_chunks_parent_id ON chunks(parent_id);
CREATE INDEX IF NOT EXISTS idx_documents_status ON documents(status);
CREATE INDEX IF NOT EXISTS idx_chunk_relations_source ON chunk_relations(source_id);
CREATE INDEX IF NOT EXISTS idx_chunk_relations_target ON chunk_relations(target_id);
