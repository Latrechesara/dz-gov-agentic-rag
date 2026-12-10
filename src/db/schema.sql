CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS joradp_chunks (
    id SERIAL PRIMARY KEY,
    doc_id TEXT NOT NULL,
    source_file TEXT NOT NULL,
    chunk_index INTEGER NOT NULL,
    issue_date TEXT,
    section TEXT,
    ministry TEXT,
    article_ref TEXT,
    content TEXT NOT NULL,
    content_tsv TSVECTOR GENERATED ALWAYS AS (
        to_tsvector('french', coalesce(ministry, '') || ' ' || coalesce(content, ''))
    ) STORED,
    embedding VECTOR(1536),
    UNIQUE (doc_id, chunk_index)
);

CREATE INDEX IF NOT EXISTS idx_joradp_chunks_tsv
    ON joradp_chunks USING GIN (content_tsv);

CREATE INDEX IF NOT EXISTS idx_joradp_chunks_embedding
    ON joradp_chunks USING hnsw (embedding vector_cosine_ops);

CREATE INDEX IF NOT EXISTS idx_joradp_chunks_ministry
    ON joradp_chunks (ministry);

CREATE INDEX IF NOT EXISTS idx_joradp_chunks_section
    ON joradp_chunks (section);

CREATE INDEX IF NOT EXISTS idx_joradp_chunks_issue_date
    ON joradp_chunks (issue_date);

CREATE TABLE IF NOT EXISTS query_logs (
    id SERIAL PRIMARY KEY,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    question TEXT NOT NULL,
    mode TEXT NOT NULL CHECK (mode IN ('simple', 'agent')),
    latency_s DOUBLE PRECISION NOT NULL,
    doc_count INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'ok',
    feedback TEXT CHECK (feedback IN ('up', 'down'))
);

CREATE INDEX IF NOT EXISTS idx_query_logs_created_at
    ON query_logs (created_at DESC);

CREATE INDEX IF NOT EXISTS idx_query_logs_mode
    ON query_logs (mode);