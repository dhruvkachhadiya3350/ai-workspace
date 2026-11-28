# AI Workspace — System Architecture Overview

## Components

1. **Frontend (`frontend/`)**: Next.js App Router + React + TypeScript + Tailwind CSS + Lucide Icons + `react-markdown` (`remark-gfm`, `rehype-highlight`, `highlight.js`). Uses `fetch` + `ReadableStream` + `AbortController` for authenticated POST SSE streaming and instant Stop Generation.
2. **Backend (`backend/`)**: Python Flask REST + SSE API, `Flask-Limiter`, Pydantic v2 validation, Argon2id password hashing, HS256 JWT HTTP-only cookie / Bearer auth, and `boto3` integrations.
3. **Bedrock Model Registry & Adapters (`backend/app/services/bedrock/`)**:
   - `discovery.py`: Queries `ListFoundationModels` and `ListInferenceProfiles`, cross-referencing ARNs and model lifecycles to classify `ON_DEMAND`, `INFERENCE_PROFILE`, `PROVISIONED`, `SPECIALIZED`, and `LEGACY`/EOL models.
   - `adapters/converse_adapter.py`: Unified `Converse` / `ConverseStream` adapter for conversational and vision models across Anthropic, Amazon, Meta, Mistral, DeepSeek, Qwen, Google, NVIDIA, Moonshot, MiniMax, Z.AI, xAI, and other Converse-compatible providers.
   - `adapters/invoke_adapter.py`: Specialized `InvokeModel` fallback for non-Converse text models.
   - `adapters/embedding_adapter.py`: Dedicated RAG embedding adapter (`InvokeModel`).
4. **Storage & RAG (`backend/app/services/storage/`, `backend/app/services/rag/`)**:
   - Pre-upload validation (allowlists, max MB limit, magic-byte & Pillow verification, UTF-8 text/code check, path sanitization).
   - Private encrypted Amazon S3 storage under `{prefix}/{user_id}/{conversation_id}/{attachment_id}_{filename}`.
   - Document extraction across PDF (`pypdf` + optional Textract OCR fallback), DOCX, XLSX, CSV, JSON, code, and images.
   - Overlapping chunker + Bedrock embeddings + `pgvector` cosine similarity retrieval strictly scoped to `(user_id, conversation_id)`.
   - Prompt injection defense wrapping untrusted document snippets in `<document_context>` tags with system-level data-only guardrails.
5. **Database (`database/schema/`)**: PostgreSQL 18 + `pgvector` (`users`, `models`, `projects`, `conversations`, `messages`, `attachments`, `document_chunks`, `usage_logs`).
