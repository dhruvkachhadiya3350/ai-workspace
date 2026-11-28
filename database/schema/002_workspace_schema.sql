-- =============================================================================
-- AI Workspace — Phases 2-7 Complete Relational + pgvector Schema
-- Target: PostgreSQL 18 + pgvector
-- Note: Assumes 001_init.sql has been applied (pgcrypto, vector, users, schema_migrations).
-- =============================================================================

-- Ensure Phase 1 prerequisites exist if executed standalone
CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS vector;

-- -----------------------------------------------------------------------------
-- Models Catalog (Phase 2)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS models (
    model_id TEXT PRIMARY KEY,
    foundation_model_id TEXT,
    provider_name TEXT NOT NULL,
    display_name TEXT NOT NULL,
    inference_mode TEXT NOT NULL CHECK (
        inference_mode IN (
            'ON_DEMAND',
            'INFERENCE_PROFILE',
            'PROVISIONED',
            'SPECIALIZED',
            'UNAVAILABLE'
        )
    ),
    target_invoke_id TEXT NOT NULL,
    inference_profile_arn TEXT,
    input_modalities JSONB NOT NULL DEFAULT '[]'::jsonb,
    output_modalities JSONB NOT NULL DEFAULT '[]'::jsonb,
    supported_inference_types JSONB NOT NULL DEFAULT '[]'::jsonb,
    supports_streaming BOOLEAN NOT NULL DEFAULT FALSE,
    supports_vision BOOLEAN NOT NULL DEFAULT FALSE,
    supports_embedding BOOLEAN NOT NULL DEFAULT FALSE,
    supports_chat BOOLEAN NOT NULL DEFAULT FALSE,
    uses_converse_api BOOLEAN NOT NULL DEFAULT TRUE,
    availability_status TEXT NOT NULL DEFAULT 'available',
    availability_reason TEXT,
    is_enabled BOOLEAN NOT NULL DEFAULT TRUE,
    pricing_meta JSONB,
    raw_metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    last_synced_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_models_provider ON models (provider_name);
CREATE INDEX IF NOT EXISTS idx_models_chat_enabled ON models (supports_chat, is_enabled);

-- -----------------------------------------------------------------------------
-- Projects (Phases 3 & 6)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS projects (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    description TEXT,
    system_prompt TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_projects_user ON projects (user_id, updated_at DESC);

-- -----------------------------------------------------------------------------
-- Conversations (Phase 3)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS conversations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    project_id UUID REFERENCES projects(id) ON DELETE SET NULL,
    title TEXT NOT NULL DEFAULT 'New Chat',
    title_auto_generated BOOLEAN NOT NULL DEFAULT FALSE,
    active_model_id TEXT,
    system_prompt TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    archived_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_conversations_user_updated
    ON conversations (user_id, updated_at DESC)
    WHERE archived_at IS NULL;

-- -----------------------------------------------------------------------------
-- Messages (Phase 3)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS messages (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    conversation_id UUID NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    parent_message_id UUID REFERENCES messages(id) ON DELETE SET NULL,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant', 'system')),
    content TEXT NOT NULL DEFAULT '',
    model_id TEXT,
    input_tokens INTEGER,
    output_tokens INTEGER,
    attachment_ids JSONB NOT NULL DEFAULT '[]'::jsonb,
    citations JSONB NOT NULL DEFAULT '[]'::jsonb,
    status TEXT NOT NULL DEFAULT 'completed' CHECK (
        status IN ('streaming', 'completed', 'stopped', 'error')
    ),
    error_detail TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    edited_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_messages_conversation_created
    ON messages (conversation_id, created_at ASC);

-- -----------------------------------------------------------------------------
-- Attachments (Phase 4)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS attachments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    conversation_id UUID NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    original_filename TEXT NOT NULL,
    sanitized_filename TEXT NOT NULL,
    file_ext TEXT NOT NULL,
    mime_type TEXT NOT NULL,
    byte_size BIGINT NOT NULL,
    sha256_hash TEXT NOT NULL,
    s3_bucket TEXT NOT NULL,
    s3_key TEXT NOT NULL,
    is_image BOOLEAN NOT NULL DEFAULT FALSE,
    extraction_method TEXT NOT NULL DEFAULT 'none' CHECK (
        extraction_method IN ('native', 'textract', 'vision_direct', 'none')
    ),
    extracted_text TEXT,
    extracted_text_chars INTEGER NOT NULL DEFAULT 0,
    chunk_count INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'uploaded' CHECK (
        status IN ('uploaded', 'extracting', 'embedding', 'ready', 'failed')
    ),
    error_message TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_attachments_user_conversation
    ON attachments (user_id, conversation_id, created_at DESC);

-- -----------------------------------------------------------------------------
-- Document Chunks & pgvector Embeddings (Phase 5)
-- Default dimension: 1024 (Amazon Titan Text Embeddings v2 / Cohere Embed v3)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS document_chunks (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    attachment_id UUID NOT NULL REFERENCES attachments(id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    conversation_id UUID NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    chunk_index INTEGER NOT NULL,
    content TEXT NOT NULL,
    token_estimate INTEGER NOT NULL DEFAULT 0,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    embedding_model_id TEXT NOT NULL,
    embedding vector(1024) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_chunks_user_convo
    ON document_chunks (user_id, conversation_id, attachment_id, chunk_index);

CREATE INDEX IF NOT EXISTS idx_chunks_embedding_hnsw
    ON document_chunks USING hnsw (embedding vector_cosine_ops);

-- -----------------------------------------------------------------------------
-- Usage & Cost Logs (Phase 7)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS usage_logs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    conversation_id UUID REFERENCES conversations(id) ON DELETE SET NULL,
    message_id UUID REFERENCES messages(id) ON DELETE SET NULL,
    attachment_id UUID REFERENCES attachments(id) ON DELETE SET NULL,
    model_id TEXT NOT NULL,
    provider_name TEXT NOT NULL,
    operation_type TEXT NOT NULL CHECK (
        operation_type IN ('chat', 'title', 'embedding', 'ocr')
    ),
    input_tokens INTEGER,
    output_tokens INTEGER,
    estimated_cost_usd NUMERIC(14, 8),
    pricing_status TEXT NOT NULL DEFAULT 'unavailable' CHECK (
        pricing_status IN ('available', 'unavailable')
    ),
    request_status TEXT NOT NULL CHECK (
        request_status IN ('success', 'stopped', 'error')
    ),
    latency_ms INTEGER,
    error_code TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_usage_logs_user_created
    ON usage_logs (user_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_usage_logs_model
    ON usage_logs (user_id, model_id);

-- -----------------------------------------------------------------------------
-- Record migration
-- -----------------------------------------------------------------------------
INSERT INTO schema_migrations (version, description)
VALUES (
    '002_workspace_schema',
    'Create models, projects, conversations, messages, attachments, document_chunks (pgvector), and usage_logs tables'
)
ON CONFLICT (version) DO NOTHING;
