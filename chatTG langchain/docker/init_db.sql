CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_trgm;

CREATE TABLE IF NOT EXISTS tenants (
    tenant_id TEXT PRIMARY KEY,
    nombre TEXT NOT NULL,
    activo BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

INSERT INTO tenants (tenant_id, nombre)
VALUES ('nacional', 'Normativa nacional'), ('giron', 'Tránsito de Girón')
ON CONFLICT (tenant_id) DO NOTHING;

CREATE TABLE IF NOT EXISTS document_chunks (
    chunk_id BIGSERIAL PRIMARY KEY,
    tenant_id TEXT NOT NULL REFERENCES tenants (tenant_id),
    vigencia INTEGER NOT NULL,
    vigencia_activa BOOLEAN NOT NULL DEFAULT TRUE,
    doc_fuente TEXT NOT NULL,
    tipo_chunk TEXT NOT NULL CHECK (tipo_chunk IN ('texto_legal', 'tabla_tarifa', 'preambulo')),
    contenido_markdown TEXT NOT NULL,
    embedding vector(1024) NOT NULL,
    tsv_contenido TSVECTOR GENERATED ALWAYS AS (
        to_tsvector('spanish', coalesce(contenido_markdown, ''))
    ) STORED,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ix_document_chunks_embedding
    ON document_chunks USING hnsw (embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS ix_document_chunks_tsv
    ON document_chunks USING gin (tsv_contenido);
CREATE INDEX IF NOT EXISTS ix_document_chunks_metadata_trgm
    ON document_chunks USING gin ((metadata ->> 'tramite') gin_trgm_ops);
CREATE INDEX IF NOT EXISTS ix_document_chunks_tenant_active
    ON document_chunks (tenant_id, vigencia_activa);

CREATE TABLE IF NOT EXISTS chat_sessions (
    session_id UUID PRIMARY KEY,
    tenant_id TEXT NOT NULL REFERENCES tenants (tenant_id),
    extracted_slots JSONB NOT NULL DEFAULT '{}'::jsonb,
    session_summary TEXT NOT NULL DEFAULT '',
    expires_at TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_chat_sessions_expires_at ON chat_sessions (expires_at);

CREATE TABLE IF NOT EXISTS chat_messages (
    message_id BIGSERIAL PRIMARY KEY,
    session_id UUID NOT NULL REFERENCES chat_sessions (session_id) ON DELETE CASCADE,
    tenant_id TEXT NOT NULL REFERENCES tenants (tenant_id),
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    content TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_chat_messages_session_created
    ON chat_messages (session_id, created_at DESC);
