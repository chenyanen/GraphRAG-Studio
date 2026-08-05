-- Full-text search with pg_jieba Chinese word segmentation

CREATE EXTENSION IF NOT EXISTS pg_jieba;

-- Add tsvector column
ALTER TABLE chunks ADD COLUMN IF NOT EXISTS tsv tsvector;

-- GIN index for fast FTS lookup
CREATE INDEX IF NOT EXISTS idx_chunks_tsv ON chunks USING GIN(tsv);

-- Auto-populate tsv on INSERT/UPDATE
CREATE OR REPLACE FUNCTION chunks_tsv_trigger() RETURNS trigger AS $$
BEGIN
  NEW.tsv := to_tsvector('jiebacfg', COALESCE(NEW.text, ''));
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trig_chunks_tsv ON chunks;
CREATE TRIGGER trig_chunks_tsv
  BEFORE INSERT OR UPDATE OF text ON chunks
  FOR EACH ROW EXECUTE FUNCTION chunks_tsv_trigger();

-- Backfill existing rows
UPDATE chunks SET tsv = to_tsvector('jiebacfg', COALESCE(text, ''))
WHERE tsv IS NULL;
