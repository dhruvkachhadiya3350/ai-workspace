# AI Workspace — Multi-Model Amazon Bedrock Platform

A full-stack multi-model AI chat and document-RAG platform powered by **Amazon Bedrock**, **Next.js (TypeScript)**, **Python Flask**, **PostgreSQL + pgvector**, **Amazon S3**, and **Amazon Textract**.

## Implemented Features (Phases 1–7)

- **Multi-Model Bedrock Registry:** Dynamic model & inference-profile discovery (`ListFoundationModels`, `ListInferenceProfiles`), capability classification (chat, streaming, vision, embedding, provisioned/EOL exclusion), provider filtering, enable/disable toggles, and adapter routing (`Converse`/`ConverseStream`, `InvokeModel`, `EmbeddingAdapter`).
- **ChatGPT/Claude-Style Workspace:** Persistent conversations, projects, full-text conversation search, real-time SSE streaming, Stop Generation, Edit & Resend, Regenerate Response, mid-conversation model switching, auto-generated titles, Dark/Light themes, Markdown + GFM tables + syntax-highlighted code blocks with Copy.
- **Document Management & RAG:** Validation + magic-byte checks, private Amazon S3 storage (AES-256), extraction for PDF/DOCX/TXT/CSV/XLSX/JSON/source code, vision image attachments, optional Amazon Textract OCR fallback, chunking, Bedrock embeddings, `pgvector` HNSW cosine retrieval, and inline document citations.
- **Security, Auth & Usage Tracking:** Argon2id password hashing, JWT HTTP-only cookies + Bearer support, per-user ownership isolation across conversations/S3/RAG, `Flask-Limiter` rate limiting, prompt-injection delimiters, and exact token/optional cost logging (`Unavailable` displayed whenever pricing is unconfigured).

## Running Locally (Windows PowerShell)

1. Configure `.env` from `.env.example` (set `DATABASE_URL` port/password, `AWS_REGION`, `AWS_PROFILE`, `SECRET_KEY`, and `S3_BUCKET_NAME` for uploads).
2. Ensure PostgreSQL 18 + `pgvector` is running and apply database schemas (`001_init.sql` and `002_workspace_schema.sql`):
   ```powershell
   psql -U postgres -p 4444 -c "CREATE DATABASE ai_workspace;"
   psql -U postgres -p 4444 -d ai_workspace -f d:\ai-platform\database\schema\001_init.sql
   psql -U postgres -p 4444 -d ai_workspace -f d:\ai-platform\database\schema\002_workspace_schema.sql
   ```
3. Start Flask backend (`d:\ai-platform\backend`):
   ```powershell
   .\.venv\Scripts\Activate.ps1
   python run.py
   ```
4. Start Next.js frontend (`d:\ai-platform\frontend`):
   ```powershell
   npm run dev
   ```
5. Open **`http://localhost:3000`** (or **`http://localhost:3000/diagnostics`** for Phase 1 DB & Bedrock health checks).

## Automated Tests & Checks

```powershell
# Backend unit tests
.\backend\.venv\Scripts\python.exe -m pytest -c backend\pytest.ini backend\tests -v

# Frontend TypeScript & production build
npm --prefix frontend run typecheck
npm --prefix frontend run build
```
