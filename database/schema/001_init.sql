-- =============================================================================
-- AI Workspace — Phase 1 Foundation Schema
-- Target: PostgreSQL 18 + pgvector
-- =============================================================================

CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS schema_migrations (
    version TEXT PRIMARY KEY,
    description TEXT NOT NULL,
    applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email TEXT NOT NULL UNIQUE,
    display_name TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    default_model_id TEXT,
    preferences JSONB NOT NULL DEFAULT '{"theme": "dark"}'::jsonb,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Development-only placeholder user so user_id ownership works across Phases 1-5
-- before Phase 6 activates full login/registration (AUTH_ENABLED=true).
INSERT INTO users (id, email, display_name, password_hash, is_active)
VALUES (
    '00000000-0000-0000-0000-000000000001',
    'dev-workspace@local.invalid',
    'Local Workspace User',
    '!dev-placeholder-cannot-login!',
    TRUE
)
ON CONFLICT (id) DO NOTHING;

INSERT INTO schema_migrations (version, description)
VALUES ('001_init', 'Enable pgcrypto and vector extensions; create schema_migrations and users tables')
ON CONFLICT (version) DO NOTHING;
